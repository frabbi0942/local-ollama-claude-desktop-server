def test_server_module_exposes_run_callable():
    from cdo.web_mcp.server import run
    assert callable(run)


def test_server_module_exposes_mcp_instance():
    """The FastMCP instance must be importable so tools can register on it."""
    from cdo.web_mcp.server import mcp
    # FastMCP's name should match what we'll write into Claude Desktop's
    # mcp.json so the user sees a stable identifier.
    assert mcp.name == "cdo-web"
