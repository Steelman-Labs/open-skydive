from typing import Any

import numpy as np
import onnx_asr
from onnx_asr.asr import TimestampedResult

from open_skydive.voice.microphone import SAMPLE_RATE
from open_skydive.voice.transcription import (
    StartUtterance,
    TranscriptionError,
    Utterance,
    Word,
)

QUANTIZATION = "int8"
MIN_SAMPLES = SAMPLE_RATE // 10
WORD_START = " "
MODEL_ALIASES = {
    "mlx-community/parakeet-tdt-0.6b-v2": "nemo-parakeet-tdt-0.6b-v2",
    "mlx-community/parakeet-tdt-0.6b-v3": "nemo-parakeet-tdt-0.6b-v3",
    "nemo-parakeet-tdt-0.6b-v2": "nemo-parakeet-tdt-0.6b-v2",
    "nemo-parakeet-tdt-0.6b-v3": "nemo-parakeet-tdt-0.6b-v3",
}


def load(model: str) -> StartUtterance:
    name = MODEL_ALIASES.get(model, model)
    quantization = QUANTIZATION if model in MODEL_ALIASES else None
    try:
        weights = onnx_asr.load_model(name, quantization=quantization)
    except Exception as error:
        raise TranscriptionError(f"Cannot load the Parakeet checkpoint {model}: {error}") from error
    decode = ParakeetDecoder(weights.with_timestamps())
    return lambda utterance_id: Utterance(utterance_id, decode)


class ParakeetDecoder:
    def __init__(self, weights: Any) -> None:
        self._model = weights

    def __call__(self, samples: np.ndarray) -> list[Word]:
        if samples.size < MIN_SAMPLES:
            return []
        try:
            result = self._model.recognize(samples, sample_rate=SAMPLE_RATE)
        except Exception as error:
            raise TranscriptionError(f"Parakeet inference failed: {error}") from error
        return words_of(result)


def words_of(result: TimestampedResult) -> list[Word]:
    if result.tokens is None or result.timestamps is None:
        raise TranscriptionError("Parakeet returned no token timestamps")
    ends = result.end_timestamps if result.end_timestamps is not None else result.timestamps
    words: list[Word] = []
    for token, start, end in zip(result.tokens, result.timestamps, ends, strict=False):
        if words and not token.startswith(WORD_START):
            last = words[-1]
            words[-1] = Word(last.text + token, last.start_s, end)
        else:
            words.append(Word(token.strip(), start, end))
    return [word for word in words if word.text.strip()]
