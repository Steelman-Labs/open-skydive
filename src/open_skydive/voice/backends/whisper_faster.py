import numpy as np
from faster_whisper import WhisperModel

from open_skydive.voice.transcription import (
    StartUtterance,
    TranscriptionError,
    Utterance,
    Word,
)

MODEL_ALIASES = {
    "mlx-community/whisper-large-v3-turbo": "large-v3-turbo",
    "mlx-community/whisper-large-v3": "large-v3",
    "mlx-community/whisper-large-v2": "large-v2",
    "mlx-community/whisper-large": "large-v3",
    "mlx-community/whisper-medium": "medium",
    "mlx-community/whisper-small": "small",
    "mlx-community/whisper-base": "base",
    "mlx-community/whisper-tiny": "tiny",
}


def load(model: str) -> StartUtterance:
    name = MODEL_ALIASES.get(model, model)
    try:
        weights = WhisperModel(name, device="auto", compute_type="auto")
    except Exception as error:
        raise TranscriptionError(f"Cannot load the Whisper checkpoint {model}: {error}") from error
    decode = WhisperDecoder(weights)
    return lambda utterance_id: Utterance(utterance_id, decode)


class WhisperDecoder:
    def __init__(self, weights: WhisperModel) -> None:
        self._model = weights

    def __call__(self, samples: np.ndarray) -> list[Word]:
        try:
            segments, _info = self._model.transcribe(
                samples,
                beam_size=1,
                temperature=0.0,
                word_timestamps=True,
                condition_on_previous_text=False,
                vad_filter=False,
            )
            words = [word for segment in segments for word in segment.words or []]
        except Exception as error:
            raise TranscriptionError(f"Whisper inference failed: {error}") from error
        return [
            Word(word.word.strip(), float(word.start), float(word.end))
            for word in words
            if word.word.strip()
        ]
