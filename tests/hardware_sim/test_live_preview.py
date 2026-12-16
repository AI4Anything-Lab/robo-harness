from __future__ import annotations

from io import BytesIO
from unittest.mock import patch

import numpy as np
from PIL import Image

from vibe.hardware_sim._live_preview import LivePreview


def test_disabled_preview_does_not_touch_image():
    LivePreview(None).publish(object())


def test_atomic_jpeg_throttling_and_force(tmp_path):
    path = tmp_path / "frames" / "preview.jpg"
    preview = LivePreview(path, interval=1)
    frame = np.zeros((4, 6, 3), dtype=np.uint8)
    with patch("vibe.hardware_sim._live_preview.time.monotonic", return_value=0):
        preview.publish(frame)
        first = path.read_bytes()
        assert Image.open(BytesIO(first)).size == (6, 4)
        frame[:] = 255
        preview.publish(frame)
        assert path.read_bytes() == first
        preview.publish(frame, force=True)
        assert path.read_bytes() != first
    assert not path.with_suffix(".tmp").exists()


def test_preview_failure_does_not_break_control(tmp_path):
    path = tmp_path / "not-a-folder"
    path.write_text("occupied")
    preview = LivePreview(path / "preview.jpg")
    preview.publish(np.zeros((4, 6, 3), dtype=np.uint8))
