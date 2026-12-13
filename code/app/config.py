"""Environment configuration for the application."""

from dataclasses import dataclass
from pathlib import Path
import os

from dotenv import load_dotenv


@dataclass(frozen=True)
class AppConfig:
    gemini_api_key: str | None
    gemini_model: str | None


def load_config() -> AppConfig:
    """Load application environment variables from a local .env, if present."""
    code_dir = Path(__file__).resolve().parent.parent
    load_dotenv(code_dir / ".env", override=False)
    return AppConfig(
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        gemini_model=os.getenv("GEMINI_MODEL") or None,
    )


def require_gemini_api_key(config: AppConfig) -> str:
    """Return the Gemini API key or raise a clear initialization error."""
    if not config.gemini_api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Set it in code/.env or the environment "
            "before initializing the LLM client."
        )
    return config.gemini_api_key
