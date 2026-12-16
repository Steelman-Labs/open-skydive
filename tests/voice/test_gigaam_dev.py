import subprocess
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from open_skydive.voice.backends import gigaam_dev
from open_skydive.voice.microphone import SAMPLE_RATE
from open_skydive.voice.transcription import TranscriptionError, Utterance, Word

OUTPUT = """\
audio: /tmp/gigaam-dev.wav
  duration:   1.000 s
run: ok
text: Привет SSH мир?
words: 0
tokens: 7
  [   0.00 ->    0.04] p=0.000 ▁При
  [   0.08 ->    0.12] p=0.000 вет
  [   1.20 ->    1.24] p=0.000 ▁S
  [   1.28 ->    1.32] p=0.000 S
  [   1.36 ->    1.40] p=0.000 H
  [   1.80 ->    1.84] p=0.000 ▁мир
  [   1.86 ->    1.88] p=0.000 ?
realtime:   60x (16.0 ms for 1.0 s)
"""


@pytest.fixture
def checkpoint(tmp_path: Path) -> Path:
    path = tmp_path / "gigaam-dev.gguf"
    path.write_bytes(b"gguf")
    return path


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.setattr(gigaam_dev.shutil, "which", lambda name: f"/opt/bin/{name}")


def pcm_of(seconds: float) -> bytes:
    return np.full(round(seconds * SAMPLE_RATE), 5000, dtype="<i2").tobytes()


def loud(seconds: float) -> np.ndarray:
    return np.full(round(seconds * SAMPLE_RATE), 0.1, dtype=np.float32)


def cli_run(monkeypatch, *results):
    calls = []

    def run(command, **options):
        calls.append((command, options))
        result = results[min(len(calls) - 1, len(results) - 1)]
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(gigaam_dev.subprocess, "run", run)
    return calls


def output(*words):
    lines = ["  duration: 1.000 s", "run: ok", f"text: {' '.join(text for text, _, _ in words)}"]
    for text, start, end in words:
        lines.append(f"  [{start:7.2f} -> {end:7.2f}] p=0.000 {text}")
    return "\n".join(lines) + "\n"


def test_token_pieces_group_into_timed_words():
    assert gigaam_dev.words_of(OUTPUT) == [
        Word("Привет", 0.0, 0.12),
        Word("SSH", 1.2, 1.4),
        Word("мир?", 1.8, 1.88),
    ]


def test_pieces_without_a_marker_continue_the_word():
    text = output(
        ("▁10", 0.0, 0.04),
        (",", 0.08, 0.12),
        ("▁MG", 0.2, 0.24),
        ("MT", 0.28, 0.32),
        ("0", 0.36, 0.4),
        ("?", 0.44, 0.48),
    )

    assert gigaam_dev.words_of(text) == [
        Word("10,", 0.0, 0.12),
        Word("MGMT0?", 0.2, 0.48),
    ]


def test_header_lines_are_not_words():
    assert gigaam_dev.words_of("audio: x.wav\ntext: привет\ntokens: 0\n") == []


def test_load_finds_the_cli_on_path_and_the_checkpoint(cli, checkpoint):
    start = gigaam_dev.load(str(checkpoint))

    assert isinstance(start(1), Utterance)


def test_a_missing_cli_fails_at_load_with_the_install_hint(monkeypatch, checkpoint):
    monkeypatch.setattr(gigaam_dev.shutil, "which", lambda name: None)

    with pytest.raises(TranscriptionError, match="transcribe-cli on PATH"):
        gigaam_dev.load(str(checkpoint))


def test_a_missing_checkpoint_fails_at_load_with_its_path(cli, tmp_path):
    missing = tmp_path / "absent.gguf"

    with pytest.raises(TranscriptionError, match=r"absent\.gguf"):
        gigaam_dev.load(str(missing))


def test_short_snapshots_skip_the_cli(checkpoint, monkeypatch):
    def unexpected(command, **options):
        raise AssertionError("the CLI must not run for a snapshot that is too short or quiet")

    monkeypatch.setattr(gigaam_dev.subprocess, "run", unexpected)
    decoder = gigaam_dev.GigaAMDevDecoder(Path("/opt/bin/transcribe-cli"), checkpoint)

    assert decoder(np.zeros(799, dtype=np.float32)) == []


def test_room_noise_is_not_sent_to_the_cli(checkpoint, monkeypatch):
    def unexpected(command, **options):
        raise AssertionError("the CLI must not run for room noise")

    monkeypatch.setattr(gigaam_dev.subprocess, "run", unexpected)
    decoder = gigaam_dev.GigaAMDevDecoder(Path("/opt/bin/transcribe-cli"), checkpoint)
    noise = np.random.default_rng(1).normal(0, 0.008, SAMPLE_RATE).astype(np.float32)

    assert decoder(noise) == []


def test_a_brief_loud_blip_below_the_speech_length_is_ignored(checkpoint, monkeypatch):
    def unexpected(command, **options):
        raise AssertionError("the CLI must not run for a blip shorter than speech")

    monkeypatch.setattr(gigaam_dev.subprocess, "run", unexpected)
    decoder = gigaam_dev.GigaAMDevDecoder(Path("/opt/bin/transcribe-cli"), checkpoint)
    blip = np.zeros(SAMPLE_RATE, dtype=np.float32)
    blip[: 2 * gigaam_dev.FRAME_SAMPLES] = 0.1

    assert decoder(blip) == []


def test_the_decoder_runs_the_cli_on_a_16khz_mono_wav_and_removes_it(checkpoint, monkeypatch):
    captured = []
    removed = []

    def run(command, **options):
        assert command[:5] == [
            "/opt/bin/transcribe-cli",
            "-q",
            "-m",
            str(checkpoint),
            "--timestamps",
        ]
        assert command[5] == "word"
        wav_path = Path(command[6])
        with wave.open(str(wav_path), "rb") as wav:
            assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
            assert wav.getnframes() == SAMPLE_RATE
        captured.append(wav_path)
        removed.append(wav_path.exists())
        return SimpleNamespace(returncode=0, stdout=OUTPUT, stderr="")

    monkeypatch.setattr(gigaam_dev.subprocess, "run", run)
    decoder = gigaam_dev.GigaAMDevDecoder(Path("/opt/bin/transcribe-cli"), checkpoint)

    words = decoder(loud(1.0))

    assert words == [
        Word("Привет", 0.0, 0.12),
        Word("SSH", 1.2, 1.4),
        Word("мир?", 1.8, 1.88),
    ]
    assert removed == [True]
    assert not captured[0].exists()


def test_a_failing_cli_reports_its_last_stderr_line(checkpoint, monkeypatch):
    cli_run(
        monkeypatch,
        SimpleNamespace(returncode=3, stdout="", stderr="info: start\nfailed to load model\n"),
    )
    decoder = gigaam_dev.GigaAMDevDecoder(Path("/opt/bin/transcribe-cli"), checkpoint)

    with pytest.raises(TranscriptionError, match="exit code 3: failed to load model"):
        decoder(loud(1.0))


def test_a_cli_timeout_becomes_a_transcription_error(checkpoint, monkeypatch):
    cli_run(monkeypatch, subprocess.TimeoutExpired(["transcribe-cli"], 60))
    decoder = gigaam_dev.GigaAMDevDecoder(Path("/opt/bin/transcribe-cli"), checkpoint)

    with pytest.raises(TranscriptionError, match="GigaAM-Dev inference failed"):
        decoder(loud(1.0))


def test_two_snapshots_that_agree_make_the_words_stable(cli, checkpoint, monkeypatch):
    cli_run(
        monkeypatch,
        SimpleNamespace(
            returncode=0,
            stdout=output(("▁Открой", 0.0, 0.04), ("▁Parent", 0.4, 0.9)),
            stderr="",
        ),
        SimpleNamespace(
            returncode=0,
            stdout=output(("▁Открой", 0.0, 0.04), ("▁Parent", 0.4, 0.9), ("▁теперь.", 1.0, 1.3)),
            stderr="",
        ),
    )
    speech = gigaam_dev.load(str(checkpoint))(3)

    speech.advance(pcm_of(1.0), final=False)
    update = speech.advance(pcm_of(1.5), final=False)

    assert update.stable_text == "Открой Parent"
    assert update.text == "Открой Parent теперь."


def test_an_empty_final_snapshot_needs_no_cli_call(cli, checkpoint, monkeypatch):
    def unexpected(command, **options):
        raise AssertionError("the CLI must not run for an empty snapshot")

    monkeypatch.setattr(gigaam_dev.subprocess, "run", unexpected)
    speech = gigaam_dev.load(str(checkpoint))(1)

    update = speech.advance(b"", final=True)

    assert update.final
    assert update.text == ""
