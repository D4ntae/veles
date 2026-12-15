import sys


def _supports_color() -> bool:
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


BOLD = "\033[1m" if _supports_color() else ""
DIM = "\033[2m" if _supports_color() else ""
CYAN = "\033[36m" if _supports_color() else ""
GREEN = "\033[32m" if _supports_color() else ""
YELLOW = "\033[33m" if _supports_color() else ""
RESET = "\033[0m" if _supports_color() else ""

_REPORT_COLORS = {
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "cyan": "\033[36m",
    "white": "\033[37m",
}
_REPORT_RESET = "\033[0m"


def colorize(text: object, color: str, enabled: bool = True) -> str:
    """Apply a report color, independent of whether stdout is a TTY."""
    value = str(text)
    if not enabled:
        return value
    return f"{_REPORT_COLORS[color]}{value}{_REPORT_RESET}"
