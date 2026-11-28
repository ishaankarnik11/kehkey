"""All server settings. Values come from environment variables or server/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVER_DIR = Path(__file__).resolve().parent.parent
PLACEHOLDER_TOKEN = "change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=SERVER_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    product_name: str = "Kehkey"
    # Friendly name of this computer. Empty means auto-detect.
    machine_name: str = ""

    # Shared secret the device sends as "Authorization: Bearer <token>".
    token: str = ""

    host: str = "0.0.0.0"
    port: int = 8000

    stt_provider: str = "whisper_local"

    whisper_model: str = "small.en"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    # 0 lets CTranslate2 choose.
    whisper_cpu_threads: int = Field(default=8, ge=0)
    whisper_beam_size: int = Field(default=5, ge=1)

    # Streaming: how speech is split into phrases.
    vad_threshold: float = Field(default=0.5, gt=0, lt=1)
    vad_min_silence_ms: int = Field(default=600, ge=100)
    vad_min_speech_ms: int = Field(default=160, ge=32)
    vad_pre_roll_ms: int = Field(default=320, ge=0)
    vad_max_segment_ms: int = Field(default=15000, ge=2000, le=29000)

    max_upload_bytes: int = 25 * 1024 * 1024
    max_stream_seconds: int = 600
    stream_idle_timeout_s: float = 15.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
