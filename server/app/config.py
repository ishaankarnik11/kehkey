"""All server settings. Values come from environment variables or server/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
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

    # whisper_local, sarvam or elevenlabs. Used when the device names none.
    stt_provider: str = "whisper_local"
    # Services the device may choose from, in menu order. One without its API
    # key is left out.
    stt_choices: str = "sarvam,whisper_local"

    # Cloud services. Keys stay in server/.env.
    api_timeout_s: float = Field(default=15.0, gt=0, le=25)
    sarvam_api_key: SecretStr = SecretStr("")
    sarvam_base_url: str = "https://api.sarvam.ai"
    sarvam_model: str = "saaras:v4"
    sarvam_language: str = "en-IN"
    # "translit" writes other Indian languages in Latin letters.
    sarvam_mode: str = "transcribe"
    # Listed prices per hour of audio, used only to estimate cost. Sarvam is in
    # rupees (0.49 per minute, pay as you go, before GST), checked 2026-11-29.
    sarvam_price_per_hour: float = Field(default=29.4, ge=0)
    elevenlabs_api_key: SecretStr = SecretStr("")
    elevenlabs_base_url: str = "https://api.elevenlabs.io"
    elevenlabs_model: str = "scribe_v3"
    elevenlabs_language: str = "en"
    elevenlabs_price_per_hour: float = Field(default=0.20, ge=0)  # US dollars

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

    # Dictation mode sends the finished text in pieces of about this many
    # characters, so the device never has to hold one very large message.
    dictation_piece_chars: int = Field(default=500, ge=20, le=4000)

    # For checking a microphone: keep a WAV copy of every stream.
    save_stream_audio: bool = False
    stream_audio_dir: Path = SERVER_DIR / "testdata" / "streams"

    max_upload_bytes: int = 25 * 1024 * 1024
    max_stream_seconds: int = 600
    stream_idle_timeout_s: float = 15.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
