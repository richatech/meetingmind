from faster_whisper import WhisperModel

_model = None

def _get_model() -> WhisperModel:
    global _model
    if _model is None:
        _model = WhisperModel("base", compute_type="int8")  # runs fine on CPU
    return _model

def transcribe(path: str) -> str:
    segments, _info = _get_model().transcribe(path)
    return " ".join(seg.text.strip() for seg in segments)