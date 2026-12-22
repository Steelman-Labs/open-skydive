import sys
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from open_skydive.voice.microphone import SAMPLE_RATE
from open_skydive.voice.transcription import TranscriptionError, Word

MODULE = "open_skydive.voice.backends.parakeet_onnx"
MODEL = "mlx-community/parakeet-tdt-0.6b-v2"
ONNX_MODEL = "nemo-parakeet-tdt-0.6b-v2"


def result(*tokens):
    return SimpleNamespace(
        text="".join(text for text, _, _ in tokens),
        tokens=[text for text, _, _ in tokens],
        timestamps=[start for _, start, _ in tokens],
        end_timestamps=[end for _, _, end in tokens],
        logprobs=None,
    )


@pytest.fixture
def onnx(monkeypatch):
    module = Mock()
    decoder = module.load_model.return_value.with_timestamps.return_value
    decoder.recognize.return_value = result((" open", 0.0, 0.4), (" menu", 0.4, 0.8))
    monkeypatch.setitem(sys.modules, "onnx_asr", module)
    monkeypatch.setitem(
        sys.modules, "onnx_asr.asr", SimpleNamespace(TimestampedResult=SimpleNamespace)
    )
    sys.modules.pop(MODULE, None)
    yield module
    sys.modules.pop(MODULE, None)


def audio_of(seconds):
    return np.zeros(round(seconds * SAMPLE_RATE), dtype=np.float32)


def test_the_mlx_checkpoint_name_maps_to_the_quantized_onnx_export(onnx):
    import_module(MODULE).load(MODEL)

    onnx.load_model.assert_called_once_with(ONNX_MODEL, quantization="int8")


def test_the_multilingual_mlx_checkpoint_maps_to_its_onnx_export(onnx):
    import_module(MODULE).load("mlx-community/parakeet-tdt-0.6b-v3")

    onnx.load_model.assert_called_once_with("nemo-parakeet-tdt-0.6b-v3", quantization="int8")


def test_another_checkpoint_is_passed_through_without_quantization(onnx):
    import_module(MODULE).load("istupakov/parakeet-tdt-0.6b-v2-onnx")

    onnx.load_model.assert_called_once_with(
        "istupakov/parakeet-tdt-0.6b-v2-onnx", quantization=None
    )


def test_a_checkpoint_that_cannot_load_fails_at_load_with_its_name(onnx):
    onnx.load_model.side_effect = OSError("repository not found")

    with pytest.raises(TranscriptionError, match=f"Parakeet checkpoint {MODEL}: repository"):
        import_module(MODULE).load(MODEL)


def test_sub_word_tokens_and_punctuation_join_into_words(onnx):
    decoder = import_module(MODULE).words_of(
        result(
            (" D", 0.0, 0.16),
            ("ra", 0.16, 0.24),
            ("w", 0.24, 0.4),
            (" three", 0.4, 0.48),
            (".", 0.64, 0.8),
        )
    )

    assert decoder == [
        Word("Draw", 0.0, pytest.approx(0.4)),
        Word("three.", 0.4, pytest.approx(0.8)),
    ]


def test_blank_tokens_are_skipped(onnx):
    words = import_module(MODULE).words_of(
        result((" ", 0.0, 0.1), (" go", 0.1, 0.4), (" ", 0.4, 0.5))
    )

    assert [word.text for word in words] == ["go"]


def test_missing_end_timestamps_fall_back_to_the_start_times(onnx):
    missing = SimpleNamespace(
        text=" go", tokens=[" go"], timestamps=[0.1], end_timestamps=None, logprobs=None
    )

    words = import_module(MODULE).words_of(missing)

    assert words == [Word("go", 0.1, 0.1)]


def test_a_result_without_timestamps_is_an_error(onnx):
    empty = SimpleNamespace(text="go", tokens=[" go"], timestamps=None, end_timestamps=None)

    with pytest.raises(TranscriptionError, match="no token timestamps"):
        import_module(MODULE).words_of(empty)


def test_audio_shorter_than_the_minimum_is_not_sent_to_the_model(onnx):
    decoder = import_module(MODULE).ParakeetDecoder(
        onnx.load_model.return_value.with_timestamps.return_value
    )

    assert decoder(audio_of(0.05)) == []
    onnx.load_model.return_value.with_timestamps.return_value.recognize.assert_not_called()


def test_a_decode_returns_timed_words(onnx):
    decoder = import_module(MODULE).ParakeetDecoder(
        onnx.load_model.return_value.with_timestamps.return_value
    )

    words = decoder(audio_of(0.5))

    assert words == [Word("open", 0.0, pytest.approx(0.4)), Word("menu", 0.4, pytest.approx(0.8))]
    samples = onnx.load_model.return_value.with_timestamps.return_value.recognize.call_args.args[0]
    assert samples.dtype == np.float32
    assert len(samples) == round(0.5 * SAMPLE_RATE)


def test_an_inference_failure_becomes_a_transcription_error(onnx):
    recognize = onnx.load_model.return_value.with_timestamps.return_value.recognize
    recognize.side_effect = RuntimeError("onnx runtime failed")
    decoder = import_module(MODULE).ParakeetDecoder(
        onnx.load_model.return_value.with_timestamps.return_value
    )

    with pytest.raises(TranscriptionError, match="onnx runtime failed"):
        decoder(audio_of(0.5))
