import sys
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from open_skydive.voice.microphone import SAMPLE_RATE
from open_skydive.voice.transcription import TranscriptionError, Word

MODULE = "open_skydive.voice.backends.whisper_faster"
MODEL = "mlx-community/whisper-large-v3-turbo"


def segments(*words):
    return [
        SimpleNamespace(
            words=[SimpleNamespace(word=text, start=start, end=end) for text, start, end in words]
        )
    ]


def pcm_of(seconds):
    return np.zeros(round(seconds * SAMPLE_RATE), dtype="<i2").tobytes()


@pytest.fixture
def faster(monkeypatch):
    module = Mock()
    module.WhisperModel.return_value.transcribe.return_value = (
        segments((" open", 0.0, 0.4), (" menu", 0.4, 0.8)),
        SimpleNamespace(),
    )
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    sys.modules.pop(MODULE, None)
    yield module
    sys.modules.pop(MODULE, None)


def test_the_mlx_checkpoint_name_maps_to_a_faster_whisper_model(faster):
    import_module(MODULE).load(MODEL)

    faster.WhisperModel.assert_called_once_with(
        "large-v3-turbo", device="auto", compute_type="auto"
    )


def test_another_checkpoint_is_passed_through(faster):
    import_module(MODULE).load("small")

    assert faster.WhisperModel.call_args.args == ("small",)


def test_a_checkpoint_that_cannot_load_fails_at_load_with_its_name(faster):
    faster.WhisperModel.side_effect = OSError("repository not found")

    with pytest.raises(TranscriptionError, match=f"Whisper checkpoint {MODEL}: repository"):
        import_module(MODULE).load(MODEL)


def test_words_are_stripped_and_blank_ones_are_skipped(faster):
    faster.WhisperModel.return_value.transcribe.return_value = (
        segments((" Покажи", 0.0, 0.4), (" ", 0.4, 0.5), (" завтра.", 0.5, 0.9)),
        SimpleNamespace(),
    )
    decoder = import_module(MODULE).WhisperDecoder(faster.WhisperModel.return_value)

    words = decoder(np.zeros(SAMPLE_RATE, dtype=np.float32))

    assert words == [Word("Покажи", 0.0, 0.4), Word("завтра.", 0.5, 0.9)]
    options = faster.WhisperModel.return_value.transcribe.call_args.kwargs
    assert options["word_timestamps"] is True
    assert options["condition_on_previous_text"] is False
    assert options["beam_size"] == 1


def test_an_inference_failure_becomes_a_transcription_error(faster):
    faster.WhisperModel.return_value.transcribe.side_effect = RuntimeError("model crashed")
    decoder = import_module(MODULE).WhisperDecoder(faster.WhisperModel.return_value)

    with pytest.raises(TranscriptionError, match="model crashed"):
        decoder(np.zeros(SAMPLE_RATE, dtype=np.float32))


def test_two_snapshots_that_agree_make_the_words_stable(faster):
    faster.WhisperModel.return_value.transcribe.side_effect = [
        (segments((" Open", 0.0, 0.4), (" Calendar", 0.4, 0.9)), SimpleNamespace()),
        (
            segments((" Open", 0.0, 0.4), (" Calendar", 0.4, 0.9), (" now.", 1.0, 1.3)),
            SimpleNamespace(),
        ),
    ]
    speech = import_module(MODULE).load(MODEL)(3)

    speech.advance(pcm_of(1.0), final=False)
    update = speech.advance(pcm_of(1.5), final=False)

    assert update.stable_text == "Open Calendar"
    assert update.text == "Open Calendar now."
