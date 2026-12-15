from __future__ import annotations


class VelesError(Exception):
    """Expected user-facing failure raised by build-system library code."""

    def __init__(self, message: str, exit_code: int = 1):
        super().__init__(message)
        self.exit_code = exit_code
