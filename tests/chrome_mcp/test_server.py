import importlib

import pytest


def test_server_module_imports_without_chrome(monkeypatch):
    """Importing server.py must not require Chrome to be running.
    Connections happen lazily inside tool calls."""
    monkeypatch.delenv("CDO_CHROME_MCP_TRANSPORT", raising=False)
    import cdo.chrome_mcp.server as srv
    importlib.reload(srv)
    assert hasattr(srv, "mcp")
    assert hasattr(srv, "client")


def test_unknown_transport_raises(monkeypatch):
    monkeypatch.setenv("CDO_CHROME_MCP_TRANSPORT", "carrier-pigeon")
    import cdo.chrome_mcp.server as srv
    importlib.reload(srv)
    with pytest.raises(ValueError, match="carrier-pigeon"):
        srv.run()
