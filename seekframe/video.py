from importlib.util import find_spec

from .extract import Unreadable

VIDEOS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
EVERY = 1.0  # seconds between frames
SAME = 2.0  # average brightness change (out of 255) below which nothing really happened


def available():
    return find_spec("cv2") is not None


def frame_at(path, second):
    import cv2

    video = cv2.VideoCapture(str(path))
    try:
        video.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
        ok, frame = video.read()
        if not ok:
            raise Unreadable(path)
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    finally:
        video.release()


def frames(path):
    """Yields (second, rgb frame), leaving out frames that look like the last one."""
    import cv2

    video = cv2.VideoCapture(str(path))
    try:
        if not video.isOpened():
            raise Unreadable(path)
        due = 0.0
        last = None
        # grab is cheap, retrieve does the expensive part
        while video.grab():
            second = video.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if second < due:
                continue
            due = second + EVERY
            ok, frame = video.retrieve()
            if not ok:
                continue
            small = cv2.resize(frame, (64, 36), interpolation=cv2.INTER_AREA)
            small = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            if last is not None and cv2.absdiff(small, last).mean() < SAME:
                continue
            last = small
            yield second, cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    except cv2.error as e:
        raise Unreadable(e) from e
    finally:
        video.release()
