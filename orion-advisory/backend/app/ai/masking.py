"""Application-side tokenisation applied before any text leaves the process."""
import re

PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("NUMBER", re.compile(r"\b\d{8,}\b")),
]


class Masker:
    def __init__(self, known: dict[str, list[str]]):
        """known: label -> sensitive literal values (account numbers, names, ids)."""
        self.forward: dict[str, str] = {}
        self.counts: dict[str, int] = {}
        for label, values in known.items():
            for value in values:
                if value and value.strip():
                    self.token(label, value.strip())

    def token(self, label: str, value: str) -> str:
        if value not in self.forward:
            self.counts[label] = self.counts.get(label, 0) + 1
            self.forward[value] = f"{label}_{self.counts[label]}"
        return self.forward[value]

    def mask(self, text: str) -> str:
        text = text or ""
        for value in sorted(self.forward, key=len, reverse=True):
            text = re.sub(rf"(?<![\w-]){re.escape(value)}(?![\w-])", self.forward[value], text, flags=re.IGNORECASE)
        for label, pattern in PATTERNS:
            text = pattern.sub(lambda match: self.token(label, match.group()), text)
        return text

    def unmask(self, text: str) -> str:
        for value, token in sorted(self.forward.items(), key=lambda item: len(item[1]), reverse=True):
            text = re.sub(rf"\b{token}\b", lambda _m, v=value: v, text)
        return text
