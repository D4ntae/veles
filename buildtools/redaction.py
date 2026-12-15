"""Exact-value redaction for diagnostics, including secrets split across reads."""

from __future__ import annotations

import re
from collections.abc import Iterable


class SecretRedactor:
    def __init__(self, values: Iterable[str]):
        secrets = sorted({value for value in values if value}, key=len, reverse=True)
        self._pattern = (
            re.compile("|".join(map(re.escape, secrets))) if secrets else None
        )
        self._keep = max((len(value) for value in secrets), default=1) - 1
        self._pending = ""

    def redact(self, text: str) -> str:
        if self._pattern is None:
            return text
        return self._pattern.sub("(redacted)", text)

    def feed(self, text: str, *, final: bool = False) -> str:
        self._pending += text
        boundary = (
            len(self._pending) if final else max(0, len(self._pending) - self._keep)
        )
        # Never emit part of a complete match that crosses the retained suffix.
        if not final and self._pattern is not None:
            for match in self._pattern.finditer(self._pending):
                if match.start() >= boundary:
                    break
                if match.end() > boundary:
                    boundary = match.start()
                    break
        output, self._pending = self._pending[:boundary], self._pending[boundary:]
        return self.redact(output)
