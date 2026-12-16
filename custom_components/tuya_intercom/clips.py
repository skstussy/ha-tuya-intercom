"""Bounded local clip decoder adapted from HA Hikvision Bridge (MIT)."""

import math
import struct
import subprocess
from pathlib import Path

RATE = 8000
FFMPEG = "ffmpeg"

MAX_SECONDS = 45
MAX_BYTES = 8 * 1024 * 1024

TEST_SOUND = "tuya-intercom://speaker-test"
LOCAL = "media-source://media_source/"
TTS = "media-source://tts/"
FORMATS = {"wav": "wav", "mp3": "mp3", "ogg": "ogg", "flac": "flac"}


def read_local(path, directories):
    """Only regular audio files under Home Assistant's configured media roots."""
    file = Path(path).resolve(strict=True)
    if not any(file.is_relative_to(Path(root).resolve()) for root in directories):
        raise ValueError("Outside media directory")
    fmt = FORMATS[file.suffix.lower().lstrip(".")]
    if not file.is_file() or file.stat().st_size > MAX_BYTES:
        raise ValueError("Invalid media file")
    with file.open("rb") as handle:
        return fmt, handle.read(MAX_BYTES + 1)


def decode(fmt, data):
    """Decode only a bounded in-memory input using the same FFmpeg as Sentinel."""
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Invalid clip size")
    pcm = subprocess.run(
        [
            FFMPEG,
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "pipe",
            "-f",
            FORMATS[fmt.lower()],
            "-i",
            "pipe:0",
            "-map",
            "0:a:0",
            "-t",
            str(MAX_SECONDS + 0.1),
            "-ac",
            "1",
            "-ar",
            str(RATE),
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=10,
        check=True,
    ).stdout
    if not pcm or len(pcm) > MAX_SECONDS * RATE * 2:
        raise ValueError("Invalid clip duration")
    return pcm


def chime():
    """Short, low-level local test tone with a smooth envelope."""
    return struct.pack(
        "<4096h",
        *(
            round(
                8000
                * math.sin(i * 2 * math.pi * 660 / RATE)
                * math.sin(math.pi * i / 4096) ** 2
            )
            for i in range(4096)
        ),
    )
