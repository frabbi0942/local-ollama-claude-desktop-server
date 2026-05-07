"""Server transport tests for cdo-mac-mcp.

Mirrors tests/chrome_mcp/test_server.py — same shape, same coverage:
the module imports without macOS dependencies, and an unknown
CDO_MAC_MCP_TRANSPORT raises ValueError.
"""

import importlib

import pytest


def test_server_module_imports(monkeypatch):
    monkeypatch.delenv("CDO_MAC_MCP_TRANSPORT", raising=False)
    import cdo.mac_mcp.server as srv
    importlib.reload(srv)
    assert hasattr(srv, "mcp")


def test_unknown_transport_raises(monkeypatch):
    monkeypatch.setenv("CDO_MAC_MCP_TRANSPORT", "carrier-pigeon")
    import cdo.mac_mcp.server as srv
    importlib.reload(srv)
    with pytest.raises(ValueError, match="carrier-pigeon"):
        srv.run()
