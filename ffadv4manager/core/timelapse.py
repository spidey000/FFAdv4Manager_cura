"""Read-only camera gate for the bed-centered Adventurer 4 Y axis."""
from collections.abc import Mapping
import math
from pathlib import Path


CENTER_Y_MM = 0.0
Y_TOLERANCE_MM = 1.0


def centered_y(position):
    if not isinstance(position, Mapping):
        return None
    value = next((v for k, v in position.items() if str(k).lower() == "y"), None)
    if isinstance(value, bool):
        return None
    try:
        y = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return y if math.isfinite(y) and abs(y - CENTER_Y_MM) <= Y_TOLERANCE_MM else None


def capture_centered_frame(output: Path, before, read_position, take_snapshot, accept_after=None):
    """Publish the JPEG only if both M114 observations are near center."""
    y_before = centered_y(before)
    if y_before is None:
        return None
    temporary = output.with_name(f".{output.stem}.pending.jpg")
    try:
        take_snapshot(temporary)
        if not temporary.is_file() or temporary.stat().st_size < 4:
            return None
        after = read_position()
        y_after = centered_y(after)
        if y_after is None or (accept_after is not None and not accept_after(after)):
            return None
        temporary.replace(output)
        return {"y_before_mm": y_before, "y_after_mm": y_after}
    finally:
        temporary.unlink(missing_ok=True)
