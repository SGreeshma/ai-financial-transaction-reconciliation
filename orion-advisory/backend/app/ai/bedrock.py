"""Thin Amazon Bedrock + Guardrails client. Fails closed: no guardrail, no model call.

The one exception is BEDROCK_ALLOW_NO_GUARDRAIL=true, which is honoured only when
RECONCILIATION_ENV=development. It is for local testing and is ignored in any other environment.
"""
from ..configuration import settings
from .tracing import Trace


class AiUnavailable(Exception):
    def __init__(self, code: str, guardrail: str = "NOT_RUN", usage: dict | None = None):
        super().__init__(code)
        self.code, self.guardrail, self.usage = code, guardrail, usage or {}


def config() -> dict:
    return {"mode": settings.env("RECONCILIATION_AI_MODE", "local").lower(), "region": settings.env("AWS_REGION", "us-east-1"),
            "model_id": settings.env("BEDROCK_MODEL_ID"), "guardrail_id": settings.env("BEDROCK_GUARDRAIL_ID"),
            "guardrail_version": settings.env("BEDROCK_GUARDRAIL_VERSION"),
            "timeout": int(settings.env("BEDROCK_TIMEOUT_SECONDS", "30")),
            "max_tokens": int(settings.env("BEDROCK_MAX_TOKENS", "700")),
            "auto_refresh_token": settings.env("BEDROCK_AUTO_REFRESH_TOKEN", "true").lower() in ("true", "1", "yes"),
            "allow_no_guardrail": settings.is_development()
            and settings.env("BEDROCK_ALLOW_NO_GUARDRAIL", "false").lower() in ("true", "1", "yes")}


def guardrail_configured(cfg) -> bool:
    return bool(cfg["guardrail_id"] and cfg["guardrail_version"])


def guardrail_skipped(cfg) -> bool:
    """True when the model is called without a guardrail (development opt-in only)."""
    return not guardrail_configured(cfg) and cfg["allow_no_guardrail"]


def _aws_code(exc) -> str:
    """The AWS error code (e.g. AccessDeniedException) is safe to show; the message may not be."""
    code = (getattr(exc, "response", None) or {}).get("Error", {}).get("Code")
    return f":{code}" if code and code != type(exc).__name__ else ""


def make_client(cfg):
    import os
    import boto3
    from botocore.config import Config

    # Prefer the official short-term token provider when local AWS credentials are
    # available. It refreshes its cached token; without source credentials, keep
    # using the explicitly configured backend-only bearer token.
    if cfg["auto_refresh_token"]:
        try:
            from aws_bedrock_token_generator import provide_token
            token = provide_token()
            if token:
                os.environ["AWS_BEARER_TOKEN_BEDROCK"] = token
        except Exception:
            if not settings.env("AWS_BEARER_TOKEN_BEDROCK"):
                raise
    return boto3.client("bedrock-runtime", region_name=cfg["region"],
                        config=Config(read_timeout=cfg["timeout"], connect_timeout=10, retries={"max_attempts": 2}))


def apply_guardrail(client, cfg, text: str, source: str) -> str:
    """Return the text to use (possibly anonymised). Blocks or errors raise."""
    try:
        response = client.apply_guardrail(
            guardrailIdentifier=cfg["guardrail_id"], guardrailVersion=cfg["guardrail_version"],
            source=source, content=[{"text": {"text": text}}])
        if response["action"] == "NONE":
            return text
        actions = []

        def collect(node):
            if isinstance(node, dict):
                if "action" in node:
                    actions.append(node["action"])
                for value in node.values():
                    collect(value)
            elif isinstance(node, list):
                for value in node:
                    collect(value)

        collect(response.get("assessments", []))
        outputs = "".join(o.get("text", "") for o in response.get("outputs", []))
        if outputs and actions and all(a in ("ANONYMIZED", "NONE") for a in actions):
            return outputs
    except Exception as exc:
        raise AiUnavailable(f"GUARDRAIL_ERROR:{type(exc).__name__}{_aws_code(exc)}", "UNAVAILABLE") from exc
    raise AiUnavailable("GUARDRAIL_BLOCKED", f"BLOCKED_{source}")


def invoke(system: str, prompt: str, client=None, trace: Trace | None = None) -> dict:
    """Guardrail in, model, guardrail out. Each step is timed into `trace` when one is given."""
    trace = trace or Trace()
    cfg = config()
    if not cfg["model_id"]:
        raise AiUnavailable("MODEL_NOT_CONFIGURED")
    skip = guardrail_skipped(cfg)
    if not (skip or guardrail_configured(cfg)):
        raise AiUnavailable("GUARDRAIL_NOT_CONFIGURED", "UNAVAILABLE")
    with trace.span("Connect to Bedrock"):
        try:
            client = client or make_client(cfg)
        except Exception as exc:
            raise AiUnavailable(f"MODEL_UNAVAILABLE:{type(exc).__name__}") from exc
    if skip:
        safe_prompt = prompt
    else:
        with trace.span("Guardrail (input)"):
            safe_prompt = apply_guardrail(client, cfg, prompt, "INPUT")
    with trace.span("Model", model_id=cfg["model_id"]) as step:
        try:
            response = client.converse(
                modelId=cfg["model_id"], system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": safe_prompt}]}],
                inferenceConfig={"maxTokens": cfg["max_tokens"], "temperature": 0})
        except Exception as exc:
            name = type(exc).__name__
            code = "MODEL_TIMEOUT" if "Timeout" in name else "MODEL_UNAVAILABLE"
            raise AiUnavailable(f"{code}:{name}{_aws_code(exc)}", "INPUT_PASSED") from exc
        usage = {"input_tokens": response.get("usage", {}).get("inputTokens", 0),
                 "output_tokens": response.get("usage", {}).get("outputTokens", 0),
                 "request_id": response.get("ResponseMetadata", {}).get("RequestId")}
        step.update(input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"])
    text = "".join(c.get("text", "") for c in response.get("output", {}).get("message", {}).get("content", []))
    if skip:
        return {"text": text, "guardrail": "SKIPPED", **usage}
    try:
        with trace.span("Guardrail (output)"):
            text = apply_guardrail(client, cfg, text, "OUTPUT")
    except AiUnavailable as exc:
        exc.usage = usage  # tokens were consumed even though the output is discarded
        raise
    return {"text": text, "guardrail": "PASSED", **usage}
