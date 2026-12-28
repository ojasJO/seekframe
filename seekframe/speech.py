from importlib.util import find_spec
from pathlib import Path

MODEL = "small"  # knows about 100 languages
LONG = 10  # seconds, short sentences are joined until they're about this long
PAUSE = 3  # but not if it's quiet for this long in between

SOUNDS = {".wav", ".mp3", ".m4a", ".flac", ".ogg"}
# seconds, shorter ones are mostly sound effects or bits of something else. those are only
# found by their name
SHORT = 10


def available():
    return find_spec("faster_whisper") is not None


class Listener:
    """Writes down what's said in a file. Downloads its model (about 480 MB) the first time."""

    def __init__(self):
        from faster_whisper import WhisperModel

        # the gpu version needs its own cuda files, and this is already 10x faster than playing it
        self.model = WhisperModel(MODEL, device="cpu", compute_type="int8", cpu_threads=8)

    def listen(self, path):
        """Returns a list of (second, text)."""
        import av
        from faster_whisper.audio import decode_audio

        try:
            sound = decode_audio(str(path))
        except (IndexError, av.FFmpegError):
            # it has no sound (that's the IndexError), or it's broken
            return []
        if Path(path).suffix.lower() in SOUNDS and len(sound) < SHORT * 16000:
            return []
        # there's also a batched mode that's faster, but its times were up to 20s off
        parts, _ = self.model.transcribe(
            sound,
            vad_filter=True,  # it makes things up when it's quiet
            beam_size=1,
            condition_on_previous_text=False,  # can get stuck repeating itself
        )
        return join((p.start, p.end, p.text) for p in parts)


def join(parts):
    """One sentence is often too short to have all the words you search for."""
    joined = []
    last = None
    for start, end, text in parts:
        if joined and start - joined[-1][0] < LONG and start - last < PAUSE:
            joined[-1][1] += " " + text.strip()
        else:
            joined.append([start, text.strip()])
        last = end
    return [(start, text) for start, text in joined if text]
