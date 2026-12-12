"""Verified AI connection state. "Connected" is reported only after a real request succeeded."""
import os
import time
import uuid
from datetime import datetime

from ..models import entities as m
from ..models.db import now
from . import bedrock
from .tracing import Trace

CONNECTED, UNAVAILABLE = "CONNECTED", "UNAVAILABLE"
GUARDRAILS_UNAVAILABLE, REQUEST_FAILED = "GUARDRAILS_UNAVAILABLE", "REQUEST_FAILED"
TTL_SECONDS = 15 * 60
_last: dict = {}  # configuration fingerprint -> {status, code, checked_at, at}

EXPLANATIONS = {
    "MODE_LOCAL": "AI is switched off (RECONCILIATION_AI_MODE=local). No model is called.",
    "MODEL_NOT_CONFIGURED": "No Bedrock model ID is configured.",
    "GUARDRAIL_NOT_CONFIGURED": "No Guardrail identifier and version are configured, so no model request is made.",
    "GUARDRAIL_ERROR": "The Guardrail could not be applied. The model was not used.",
    "GUARDRAIL_BLOCKED": "The Guardrail blocked the request or the reply.",
    "MODEL_TIMEOUT": "The model did not answer within the time limit.",
    "MODEL_UNAVAILABLE": "Bedrock rejected or could not receive the request. Check credentials, region and "
                         "model access.",
    "INVALID_JSON": "The model reply was not in the required structure and was discarded.",
    "INVALID_TOKEN": "The short-term Bedrock API key is expired or invalid. Refresh it and restart the backend.",
    "ACCESS_DENIED": "AWS denied the Bedrock request. Check that the short-term key is valid and that the configured resources and region are authorized.",
}


def explain_code(code: str | None) -> str | None:
    if not code:
        return None
    base, *detail = code.split(":")
    if "AccessDeniedException" in detail:
        if base == "GUARDRAIL_ERROR":
            return ("AWS denied bedrock:ApplyGuardrail. Grant that action on the configured guardrail and confirm "
                    "its identifier, version and AWS region match the deployment.")
        if base.startswith("MODEL_"):
            return ("AWS denied model inference. Grant bedrock:InvokeModel on the configured model and confirm "
                    "the model is enabled in the configured AWS region.")
        return EXPLANATIONS["ACCESS_DENIED"]
    if any(word in code.lower() for word in ("invalidtoken", "expiredtoken", "authentication failed")):
        return EXPLANATIONS["INVALID_TOKEN"]
    text = EXPLANATIONS.get(base, "The AI request failed.")
    return f"{text} ({detail[-1]})" if detail else text


def status_of(code: str) -> str:
    if code == "OK":
        return CONNECTED
    if code.startswith(("GUARDRAIL_ERROR", "GUARDRAIL_NOT_CONFIGURED")):
        return GUARDRAILS_UNAVAILABLE
    if code in ("MODE_LOCAL", "MODEL_NOT_CONFIGURED"):
        return UNAVAILABLE
    return REQUEST_FAILED


def _fingerprint(cfg) -> tuple:
    return (cfg["mode"], cfg["region"], cfg["model_id"], cfg["guardrail_id"], cfg["guardrail_version"],
            cfg["allow_no_guardrail"])


def note(code: str, cfg=None) -> None:
    """Remember the outcome of any real request."""
    cfg = cfg or bedrock.config()
    _last[_fingerprint(cfg)] = {"code": code, "checked_at": now(), "at": time.monotonic()}


def _configuration_problem(cfg) -> str | None:
    if cfg["mode"] != "bedrock":
        return "MODE_LOCAL"
    if not cfg["model_id"]:
        return "MODEL_NOT_CONFIGURED"
    if not (bedrock.guardrail_configured(cfg) or bedrock.guardrail_skipped(cfg)):
        return "GUARDRAIL_NOT_CONFIGURED"
    return None


def ping(session, actor: str, client=None) -> str:
    """One tiny real request through both guardrail checks and the model. Returns an outcome code."""
    cfg = bedrock.config()
    problem = _configuration_problem(cfg)
    if problem:
        return problem
    log = m.AiLog(actor=actor, purpose="health", mode="bedrock", model_id=cfg["model_id"],
                  prompt_version="health-1", request_id=str(uuid.uuid4()))
    trace, code = Trace(), "OK"
    try:
        reply = bedrock.invoke("Reply with the single word OK.", "Connectivity check.", client=client, trace=trace)
        log.request_id = reply["request_id"] or log.request_id
        log.input_tokens, log.output_tokens = reply["input_tokens"], reply["output_tokens"]
        log.guardrail_outcome = reply["guardrail"]
    except bedrock.AiUnavailable as exc:
        code = exc.code
        log.error_status, log.guardrail_outcome = code[:60], exc.guardrail
    log.latency_ms, log.trace = trace.total_ms(), trace.spans
    session.add(log)
    note(code, cfg)
    return code


def check(session, actor: str, *, force=False, client=None) -> dict:
    cfg = bedrock.config()
    code = _configuration_problem(cfg)
    checked_at: datetime | None = now()
    if code is None:
        last = _last.get(_fingerprint(cfg))
        if force or last is None or time.monotonic() - last["at"] > TTL_SECONDS:
            ping(session, actor, client)
            last = _last[_fingerprint(cfg)]
        code, checked_at = last["code"], last["checked_at"]
    status = status_of(code)
    auth_configured = any(os.environ.get(name) for name in (
        "AWS_BEARER_TOKEN_BEDROCK", "AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_WEB_IDENTITY_TOKEN_FILE"))
    auth_error = any(word in code.lower() for word in ("invalidtoken", "expiredtoken", "authentication failed"))
    guardrail_denied = code.startswith("GUARDRAIL_ERROR")
    model_tested = not guardrail_denied and code not in ("GUARDRAIL_NOT_CONFIGURED", "MODEL_NOT_CONFIGURED", "MODE_LOCAL")
    return {
        "status": status, "code": None if code == "OK" else code, "message": explain_code(None if code == "OK" else code),
        "checked_at": checked_at.isoformat() if checked_at else None, "mode": cfg["mode"], "region": cfg["region"],
        "model_id": cfg["model_id"] or None,
        "guardrail_configured": bool(cfg["guardrail_id"] and cfg["guardrail_version"]),
        "guardrail_version": cfg["guardrail_version"] or None,
        "authentication_configured": bool(auth_configured),
        "authentication_valid": True if status == CONNECTED else False if auth_error else None,
        "token_status": "VALID" if status == CONNECTED else "INVALID_OR_EXPIRED" if auth_error else "UNKNOWN",
        "bedrock_runtime_status": "CONNECTED" if status == CONNECTED else "NOT_TESTED" if guardrail_denied else "FAILED" if model_tested else "NOT_CONFIGURED",
        "model_accessible": True if status == CONNECTED else False if model_tested else None,
    }
