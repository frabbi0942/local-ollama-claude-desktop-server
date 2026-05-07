from cdo.web_mcp.config import CamofoxConfig


def test_default_config_local_camofox():
    cfg = CamofoxConfig()
    assert cfg.base_url == "http://localhost:9377"
    assert cfg.user_id == "cdo-web-mcp"
    assert cfg.request_timeout == 30
    assert cfg.api_key is None


def test_load_from_env(monkeypatch):
    monkeypatch.setenv("CAMOFOX_URL", "http://example.com:9999")
    monkeypatch.setenv("CAMOFOX_USER_ID", "custom-user")
    monkeypatch.setenv("CAMOFOX_API_KEY", "secret-key")
    monkeypatch.setenv("CAMOFOX_TIMEOUT", "60")
    cfg = CamofoxConfig.from_env()
    assert cfg.base_url == "http://example.com:9999"
    assert cfg.user_id == "custom-user"
    assert cfg.api_key == "secret-key"
    assert cfg.request_timeout == 60


def test_load_from_env_with_no_overrides(monkeypatch):
    monkeypatch.delenv("CAMOFOX_URL", raising=False)
    monkeypatch.delenv("CAMOFOX_USER_ID", raising=False)
    monkeypatch.delenv("CAMOFOX_API_KEY", raising=False)
    monkeypatch.delenv("CAMOFOX_TIMEOUT", raising=False)
    cfg = CamofoxConfig.from_env()
    assert cfg.base_url == "http://localhost:9377"
    assert cfg.user_id == "cdo-web-mcp"
