"""Experimental read-only M114 Z-change driven capture for FlashForge Adventurer 4.

Samples printer coordinates. Requires *two stable* observations at a higher
quantized layer before taking a camera snapshot; the bed must also be near Y=0
before and after the JPEG. Neither coordinate is a synchronized firmware event.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import threading
from bisect import bisect_right

from ffadv4manager.core.timelapse import capture_centered_frame

PRINTING = {"BUILDING", "BUILDING_FROM_SD", "PRINTING"}


def layer_from_position(payload, height, layer_heights=None):
    if not isinstance(payload, dict) or not 0.06 <= height <= 0.4:
        return None
    z = next((value for key, value in payload.items() if str(key).lower() == "z"), None)
    try:
        z = float(z)
    except (TypeError, ValueError):
        return None
    if not 0.06 <= z < 260:
        return None
    if layer_heights:
        if z < layer_heights[0] - .06 or z > layer_heights[-1] + .6:
            return None
        return max(1, min(len(layer_heights), bisect_right(layer_heights, z + .025)))
    return max(1, round(z / height))


class LayerCapture:
    """Popen-compatible capture worker used by the existing timelapse lifecycle."""
    def __init__(self, argv, folder, status_reader, *, height=0.2, poll_interval=2.0, layer_heights=None):
        self.argv = list(argv)
        self.folder = Path(folder)
        self.status_reader = status_reader
        self.height = height
        self.layer_heights = layer_heights
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="AD4-M114-layer-capture", daemon=True)
        self._thread.start()

    def poll(self):
        return None if self._thread.is_alive() else 0

    def terminate(self):
        self._stop.set()

    def kill(self):
        self.terminate()

    def wait(self, timeout=None):
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise subprocess.TimeoutExpired("layer-capture", timeout)
        return 0

    def _position(self):
        if self._stop.is_set():
            raise RuntimeError("Capture stopped")
        result = subprocess.run([*self.argv, "position", "--json"],
                                capture_output=True, text=True, timeout=8, check=False)
        if result.returncode:
            raise RuntimeError("Unable to read printer position")
        return json.loads(result.stdout)

    def _snapshot(self, frame):
        result = subprocess.run([*self.argv, "camera", "snapshot", str(frame)],
                                capture_output=True, text=True, timeout=12, check=False)
        if result.returncode:
            raise RuntimeError("Unable to read camera snapshot")

    def _run(self):
        last_layer = 0
        candidate = None
        stable = 0
        while not self._stop.wait(self.poll_interval):
            try:
                if self.status_reader:
                    status = self.status_reader()
                    if str(status.get("machine_status", "")).upper() not in PRINTING:
                        candidate, stable = None, 0
                        continue
                coords = self._position()
                layer = layer_from_position(coords, self.height, self.layer_heights)
            except (OSError, ValueError, TypeError, RuntimeError, subprocess.TimeoutExpired):
                continue
            if layer is None or layer <= last_layer:
                candidate, stable = None, 0
                continue
            if layer == candidate:
                stable += 1
            else:
                candidate, stable = layer, 1
            if stable < 2:
                continue
            if self._stop.is_set():
                break
            stamp = datetime.now(timezone.utc)
            frame = self.folder / ("frame-" + stamp.strftime("%Y%m%dT%H%M%S-%f") + ".jpg")
            try:
                center = capture_centered_frame(
                    frame, coords, self._position, self._snapshot,
                    accept_after=lambda after: not self._stop.is_set() and
                    layer_from_position(after, self.height, self.layer_heights) == layer,
                )
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
                continue
            if center is None:
                continue
            last_layer, candidate, stable = layer, None, 0
            try:
                with (self.folder / "timelapse.jsonl").open("a", encoding="utf-8") as manifest:
                    manifest.write(json.dumps({"timestamp": stamp.isoformat(), "image": frame.name,
                                               "estimated_layer": layer, **center}) + "\n")
            except OSError:
                pass  # The accepted frame remains valid even when metadata cannot be saved.
