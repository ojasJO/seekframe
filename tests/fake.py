import io

import numpy as np
from PIL import Image

from seekframe.extract import Unreadable

COLOURS = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255)}


class FakeClip:
    """The real model is too big for tests. This one only understands colours."""

    def __init__(self):
        self.batches = []

    def prepare(self, data):
        try:
            return np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).mean(axis=(0, 1))
        except OSError as e:
            raise Unreadable(e) from e

    def prepare_frame(self, frame):
        return frame.mean(axis=(0, 1))

    def embed_images(self, prepared):
        self.batches.append(len(prepared))
        vectors = np.stack(prepared).astype(np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    def embed_text(self, text):
        return np.array(COLOURS[text], dtype=np.float32) / 255
