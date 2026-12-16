from __future__ import annotations

from io import BytesIO
import logging
from pathlib import Path
import time
from typing import Any

logger = logging.getLogger(__name__)


class LivePreview:
    """Optional, best-effort camera output; never advances the simulation."""

    def __init__(self, path: Path | None, interval: float = 0.15) -> None:
        self.path = path
        self.interval = interval
        self._last = float("-inf")

    def publish(self, rgb: Any, *, force: bool = False) -> None:
        if self.path is None:
            return
        now = time.monotonic()
        if not force and now - self._last < self.interval:
            return
        self._last = now
        try:
            from PIL import Image

            stream = BytesIO()
            Image.fromarray(rgb).save(stream, format="JPEG", quality=85)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_bytes(stream.getvalue())
            temporary.replace(self.path)
        except Exception:
            # Presentation output must not prevent stop or other control actions.
            logger.warning("Camera preview could not be published", exc_info=False)
