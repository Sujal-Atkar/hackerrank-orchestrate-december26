from app.config import AppConfig, load_config, require_gemini_api_key


def test_config_loads_environment_values(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")

    config = load_config()

    assert config.gemini_api_key == "test-key"
    assert config.gemini_model == "test-model"


def test_missing_api_key_has_clear_error():
    config = AppConfig(gemini_api_key=None, gemini_model="test-model")

    try:
        require_gemini_api_key(config)
    except RuntimeError as error:
        assert "GEMINI_API_KEY is missing" in str(error)
    else:
        raise AssertionError("missing API key should raise a clear error")
