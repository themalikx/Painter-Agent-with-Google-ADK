"""The 200x200 digital canvas shared by the Painter's tools and the callbacks.

Each ADK session gets its own Canvas. Canvases are kept in a small registry
keyed by session id, and every change goes through a lock. The model may ask
for several drawing tools at once, and ADK can run those calls in parallel, so
without the lock two tools could each start from the old picture and one of
the changes would be lost.
"""

from __future__ import annotations

import io
import threading
from pathlib import Path

from PIL import Image, ImageDraw

CANVAS_SIZE = 200
BACKGROUND_COLOR = "#FFFFFF"


class Canvas:
    """A thread-safe RGB canvas of CANVAS_SIZE x CANVAS_SIZE pixels."""

    def __init__(self, size: int = CANVAS_SIZE, background: str = BACKGROUND_COLOR):
        self.size = size
        self.lock = threading.Lock()
        self.image = Image.new("RGB", (size, size), background)
        self.history: list[str] = []
        """What has been drawn so far, in order, so the Painter knows where things are."""

    def draw(self) -> ImageDraw.ImageDraw:
        """Return a drawing handle. Call it only while holding ``self.lock``."""
        return ImageDraw.Draw(self.image)

    def reset(self, background: str) -> None:
        self.image = Image.new("RGB", (self.size, self.size), background)
        self.history = []

    def history_text(self, limit: int = 80) -> str:
        """Numbered drawing history (newest `limit` entries) for the Painter's prompt."""
        with self.lock:
            entries = list(enumerate(self.history, start=1))[-limit:]
        if not entries:
            return "(nothing drawn yet: the canvas is blank)"
        return "\n".join(f"{number}. {entry}" for number, entry in entries)

    def to_png_bytes(self, scale: int = 1) -> bytes:
        """Encode the canvas as PNG, optionally enlarged `scale` times.

        Enlarging uses nearest-neighbour resampling, so every canvas pixel
        becomes a sharp scale x scale block and no detail is invented.
        """
        with self.lock:
            image = self.image.copy()
        if scale > 1:
            image = image.resize((self.size * scale, self.size * scale), Image.NEAREST)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.image.save(path, format="PNG")


_registry: dict[str, Canvas] = {}
_registry_lock = threading.Lock()


def get_canvas(session_id: str) -> Canvas:
    """Return this session's canvas, creating a blank one the first time."""
    with _registry_lock:
        if session_id not in _registry:
            _registry[session_id] = Canvas()
        return _registry[session_id]
