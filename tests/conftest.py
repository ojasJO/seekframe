import pytest

from seekframe import meaning, ocr, speech


@pytest.fixture(autouse=True)
def no_real_models(monkeypatch):
    # slow, and github doesn't have them. tests that need one pass in a fake
    monkeypatch.setattr(ocr, "available", lambda: False)
    monkeypatch.setattr(speech, "available", lambda: False)
    monkeypatch.setattr(meaning, "available", lambda: False)
