from cdo.mac_mcp.config import MacConfig


def test_safe_mode_default(monkeypatch):
    monkeypatch.delenv("CDO_MAC_MCP_DANGER_MODE", raising=False)
    cfg = MacConfig.from_env()
    assert cfg.danger_mode is False


def test_danger_mode_explicit_one(monkeypatch):
    monkeypatch.setenv("CDO_MAC_MCP_DANGER_MODE", "1")
    cfg = MacConfig.from_env()
    assert cfg.danger_mode is True


def test_danger_mode_truthy_strings(monkeypatch):
    for v in ("true", "yes", "TRUE", "True"):
        monkeypatch.setenv("CDO_MAC_MCP_DANGER_MODE", v)
        assert MacConfig.from_env().danger_mode is True


def test_danger_mode_falsy_strings(monkeypatch):
    for v in ("0", "false", "no", ""):
        monkeypatch.setenv("CDO_MAC_MCP_DANGER_MODE", v)
        assert MacConfig.from_env().danger_mode is False
