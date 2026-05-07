from cdo.chrome_mcp.config import ChromeConfig


def test_default_values(monkeypatch):
    for k in ("CDO_CHROME_MCP_CDP_URL", "CDO_CHROME_MCP_CONNECT_TIMEOUT"):
        monkeypatch.delenv(k, raising=False)
    cfg = ChromeConfig.from_env()
    assert cfg.cdp_url == "http://localhost:9222"
    assert cfg.connect_timeout == 5.0


def test_env_override(monkeypatch):
    monkeypatch.setenv("CDO_CHROME_MCP_CDP_URL", "http://localhost:9333")
    monkeypatch.setenv("CDO_CHROME_MCP_CONNECT_TIMEOUT", "12.5")
    cfg = ChromeConfig.from_env()
    assert cfg.cdp_url == "http://localhost:9333"
    assert cfg.connect_timeout == 12.5
