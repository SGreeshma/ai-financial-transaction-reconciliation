"""Local traces of AI calls: each call is split into timed steps, stored with its AI log row.

Bedrock calls carry the token counts AWS reports. Local mode calls no model, so its input tokens are an
estimate of the prompt that would have been sent (about 4 characters per token) and are flagged as estimated.
"""
import math
import time
from contextlib import contextmanager

CHARS_PER_TOKEN = 4


def estimate_tokens(text: str | None) -> int:
    return math.ceil(len(text or "") / CHARS_PER_TOKEN)


class Trace:
    def __init__(self):
        self._started = time.perf_counter()
        self.spans: list[dict] = []

    @contextmanager
    def span(self, name: str, **attributes):
        """Time one step. The yielded dict can receive extra attributes (tokens, guardrail outcome...)."""
        entry = {"name": name, "offset_ms": self._ms(self._started), **attributes}
        start = time.perf_counter()
        try:
            yield entry
            entry.setdefault("status", "OK")
        except Exception as exc:
            entry["status"] = getattr(exc, "code", None) or type(exc).__name__
            raise
        finally:
            entry["ms"] = self._ms(start)
            self.spans.append(entry)

    def total_ms(self) -> int:
        return int((time.perf_counter() - self._started) * 1000)

    @staticmethod
    def _ms(since: float) -> float:
        return round((time.perf_counter() - since) * 1000, 2)
