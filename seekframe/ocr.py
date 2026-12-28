from importlib.util import find_spec


def available():
    # it can run without torch too, but that took 3s a page instead of under 1
    return find_spec("rapidocr") is not None and find_spec("torch") is not None


class Reader:
    """Reads the text in pictures. Downloads its model (about 30 MB) the first time."""

    def __init__(self):
        import torch
        from rapidocr import EngineType, RapidOCR

        self.engine = RapidOCR(
            params={
                "Global.log_level": "error",
                "Det.engine_type": EngineType.TORCH,
                "Rec.engine_type": EngineType.TORCH,
                "EngineConfig.torch.use_cuda": torch.cuda.is_available(),
                "Rec.rec_batch_num": 16,
            }
        )

    def read(self, image):
        """Takes a PIL image, returns its lines of text joined together."""
        return self.look(image)[0]

    def look(self, image):
        """The text, and if it's sideways: then most lines are taller than they're wide."""
        import numpy as np

        bgr = np.asarray(image.convert("RGB"))[:, :, ::-1]
        # cls is for upside down text, not worth the time
        found = self.engine(bgr, use_cls=False)
        if not found.txts:
            return "", False
        width, height = np.ptp(found.boxes, axis=1).T
        return "\n".join(found.txts), bool(np.median(height / width) > 1)
