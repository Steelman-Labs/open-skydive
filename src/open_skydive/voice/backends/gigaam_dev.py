import os
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from open_skydive.voice.microphone import SAMPLE_RATE
from open_skydive.voice.transcription import (
    StartUtterance,
    TranscriptionError,
    Utterance,
    Word,
)

CLI_NAME = "transcribe-cli"
CLI_TIMEOUT_S = 60.0
# Below this many samples (50 ms at 16 kHz) the encoder has too few frames for a word.
MIN_SAMPLES = 800
WORD_MARK = "\u2581"
TOKEN_TIMING = re.compile(r"^\s*\[\s*([0-9.]+)\s*->\s*([0-9.]+)\]\s+p=[0-9.eE+-]+\s+(.*)$")


def load(model: str) -> StartUtterance:
    cli = find_cli()
    checkpoint = Path(model).expanduser()
    if not checkpoint.is_file():
        raise TranscriptionError(
            f"Cannot find the GigaAM-Dev checkpoint {checkpoint}. Download a GigaAM-Dev GGUF "
            "from https://huggingface.co/alesha-pro/GigaAM-Dev-GGUF and set SPEECH_MODEL to "
            "its path."
        )
    decode = GigaAMDevDecoder(cli, checkpoint)
    return lambda utterance_id: Utterance(utterance_id, decode)


def find_cli() -> Path:
    path = shutil.which(CLI_NAME)
    if path is None:
        raise TranscriptionError(
            f"Cannot find {CLI_NAME} on PATH. Get it from the transcribe.cpp releases at "
            "https://github.com/handy-computer/transcribe.cpp or build it from source."
        )
    return Path(path)


class GigaAMDevDecoder:
    def __init__(self, cli: Path, checkpoint: Path) -> None:
        self._cli = cli
        self._checkpoint = checkpoint

    def __call__(self, samples: np.ndarray) -> list[Word]:
        if samples.size < MIN_SAMPLES:
            return []
        wav = write_wav(samples)
        try:
            completed = run_cli(self._cli, self._checkpoint, wav)
        finally:
            wav.unlink(missing_ok=True)
        if completed.returncode != 0:
            lines = (completed.stderr or completed.stdout).strip().splitlines()
            reason = lines[-1] if lines else "no output"
            raise TranscriptionError(
                f"GigaAM-Dev inference failed with exit code {completed.returncode}: {reason}"
            )
        return words_of(completed.stdout)


def write_wav(samples: np.ndarray) -> Path:
    descriptor, name = tempfile.mkstemp(prefix="gigaam-dev-", suffix=".wav")
    os.close(descriptor)
    wav = Path(name)
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(wav), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(pcm.tobytes())
    return wav


def run_cli(cli: Path, checkpoint: Path, wav: Path) -> subprocess.CompletedProcess[str]:
    command = [str(cli), "-q", "-m", str(checkpoint), "--timestamps", "word", str(wav)]
    try:
        return subprocess.run(
            command, capture_output=True, text=True, timeout=CLI_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise TranscriptionError(f"GigaAM-Dev inference failed: {error}") from error


def words_of(output: str) -> list[Word]:
    """Group transcribe-cli token timings into words.

    The CLI prints SentencePiece pieces: ``▁`` starts a new word, and pieces
    without it, punctuation included, continue the word before.
    """
    words: list[Word] = []
    text = ""
    start = end = 0.0
    for line in output.splitlines():
        match = TOKEN_TIMING.match(line)
        if match is None:
            continue
        begin, finish, piece = float(match.group(1)), float(match.group(2)), match.group(3)
        if piece.startswith(WORD_MARK) or piece == " ":
            if text:
                words.append(Word(text, start, end))
            text, start = "", 0.0
            piece = piece.removeprefix(WORD_MARK)
        if not piece:
            continue
        if not text:
            start = begin
        text += piece
        end = finish
    if text:
        words.append(Word(text, start, end))
    return words
