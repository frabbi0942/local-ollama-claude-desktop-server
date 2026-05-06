from fastapi.testclient import TestClient

from cdo.server import create_app


def test_healthz_returns_200():
    app = create_app()
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_unknown_route_404():
    app = create_app()
    client = TestClient(app)
    assert client.get("/nope").status_code == 404


def test_cdoerror_renders_anthropic_format():
    """Verify the global exception handler converts CDOError to Anthropic JSON."""
    from cdo.errors import ModelNotInstalled

    app = create_app()

    @app.get("/__test_raise")
    async def _raise():
        raise ModelNotInstalled("qwen3:bogus")

    client = TestClient(app)
    resp = client.get("/__test_raise")
    assert resp.status_code == 404
    body = resp.json()
    assert body["type"] == "error"
    assert body["error"]["type"] == "not_found_error"
    assert "qwen3:bogus" in body["error"]["message"]
