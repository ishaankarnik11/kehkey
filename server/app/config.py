"""All server settings. Values come from environment variables or server/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SERVER_DIR = Path(__file__).resolve().parent.parent
ENGINES_DIR = SERVER_DIR.parent / "engines"  # downloaded programs and models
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

    # whisper_local, whisper_gpu, sarvam or elevenlabs. Used when the device names
    # none.
    stt_provider: str = "whisper_local"
    # Services the device may choose from, in menu order. One without its API
    # key, or not installed, is left out.
    stt_choices: str = "sarvam,whisper_local,whisper_gpu"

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

    # Whisper on the graphics card (whisper.cpp), installed by
    # tools/setup_whisper_gpu.py. The port is used on this computer only.
    whisper_gpu_program: Path = ENGINES_DIR / "whisper" / "bin" / "whisper-server.exe"
    whisper_gpu_model: Path = ENGINES_DIR / "whisper" / "ggml-large-v3.bin"
    whisper_gpu_port: int = Field(default=8178, ge=1, le=65535)

    # Streaming: how speech is split into phrases.
    vad_threshold: float = Field(default=0.5, gt=0, lt=1)
    vad_min_silence_ms: int = Field(default=600, ge=100)
    vad_min_speech_ms: int = Field(default=160, ge=32)
    vad_pre_roll_ms: int = Field(default=320, ge=0)
    vad_max_segment_ms: int = Field(default=15000, ge=2000, le=29000)

    # Dictation types nothing until the end, so its audio is not cut at pauses but
    # transcribed in stretches up to this long, which is far more accurate. 0 cuts
    # at pauses as in live mode. Cloud services accept less than 30 s.
    dictation_stretch_ms: int = Field(default=28000, ge=0, le=29000)

    # Dictation mode sends the finished text in pieces of about this many
    # characters, so the device never has to hold one very large message.
    dictation_piece_chars: int = Field(default=500, ge=20, le=4000)

    # Cleaning up dictated text before it is typed: off, light (tidy, keeping the
    # words) or smart (also format and reword by kind: email, message, list). Uses
    # models in Ollama on this computer. See app/refine/.
    refine_level: str = "off"
    # Levels the device may choose in its menu. The level above is used until one
    # is chosen.
    refine_choices: str = "off,light,smart"
    # A general Ollama model such as qwen3:8b, or S1-mini (a small model made for
    # this job; add it with tools/setup_s1_mini.py).
    refine_model: str = "S1-mini"
    # "smart" only: the model that classifies, rewrites and lays out. The model
    # above does the second pass when a rewrite is refused. The limit covers both;
    # the device waits 30 s at most.
    refine_smart_model: str = "qwen3:8b"
    refine_smart_timeout_s: float = Field(default=20.0, gt=0, le=22)
    # "smart" only: also have a model compare each rewrite with what was said. Off:
    # it cost about a second and rarely found a real fault. An empty model name
    # means the smart model above.
    refine_review: bool = False
    refine_review_model: str = ""
    # S1-mini only: casual, semi-casual, semi-formal or formal.
    refine_s1_styling: str = "semi-formal"
    # S1-mini only: put spoken lists on lines of their own, for a device that says
    # it can type new lines.
    refine_lists: bool = True
    ollama_url: str = "http://127.0.0.1:11434"
    # Longer than this and only the code rules are applied.
    refine_timeout_s: float = Field(default=10.0, gt=0, le=20)
    # Your own phrases (private, never committed). See dictionary.example.json.
    refine_dictionary: Path = SERVER_DIR / "dictionary.json"
    # Log which refinement steps ran, how long each took and what it decided (no
    # dictated words unless refine_record is on). See tools/graph_report.py.
    refine_trace: bool = True
    refine_trace_file: Path = SERVER_DIR / "testdata" / "graph.jsonl"
    # Keep each dictation before and after, to build examples. Off by default:
    # it stores what you said.
    refine_record: bool = False
    refine_record_file: Path = SERVER_DIR / "testdata" / "refine.jsonl"

    # For checking a microphone: keep a WAV copy of every stream.
    save_stream_audio: bool = False
    stream_audio_dir: Path = SERVER_DIR / "testdata" / "streams"

    max_upload_bytes: int = 25 * 1024 * 1024
    max_stream_seconds: int = 600
    stream_idle_timeout_s: float = 15.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
