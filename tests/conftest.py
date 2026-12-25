import pytest

from seekframe import ocr


@pytest.fixture(autouse=True)
def no_real_ocr(monkeypatch):
    # slow, and github doesn't have it. tests that need ocr pass in a fake one
    monkeypatch.setattr(ocr, "available", lambda: False)
