"""What the app remembers on this computer."""

from PySide6.QtCore import QSettings

from .editor import Margins


def settings() -> QSettings:
    return QSettings("FreeformLabel", "FreeformLabel")


def _margins_key(width_mm: float, height_mm: float) -> str:
    return f"margins/{width_mm:g}x{height_mm:g}"


def saved_margins(width_mm: float, height_mm: float) -> Margins | None:
    """The calibrated margins of this label size, if there are any."""
    text = settings().value(_margins_key(width_mm, height_mm), "")
    try:
        margins = Margins(*map(float, text.split()))
    except (AttributeError, TypeError, ValueError):
        return None
    return margins if all(0 <= mm <= 20 for mm in margins) else None


def save_margins(width_mm: float, height_mm: float, margins: Margins) -> None:
    settings().setValue(_margins_key(width_mm, height_mm), " ".join(f"{mm:g}" for mm in margins))
