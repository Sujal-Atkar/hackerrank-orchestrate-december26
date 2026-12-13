"""Minimal native Google Gemini client initialization."""

from google import genai

from app.config import AppConfig, require_gemini_api_key


def initialize_gemini_client(config: AppConfig) -> genai.Client:
    """Initialize the Google Gen AI client. Does not make a model request."""
    api_key = require_gemini_api_key(config)
    return genai.Client(api_key=api_key)
