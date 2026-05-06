import respx
from fastapi.testclient import TestClient

from cdo.config import Config
from cdo.server import create_app


def test_v1_models_lists_aliases_and_passthrough():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    app = create_app(cfg)
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").respond(
            200,
            json={"models": [{"name": "qwen3:32b"}, {"name": "gemma3:12b"}]},
        )
        client = TestClient(app)
        resp = client.get("/v1/models")
        assert resp.status_code == 200
        body = resp.json()
        names = {m["id"] for m in body["data"]}
        # Aliases AND raw tags both appear.
        assert "claude-opus-4-7" in names
        assert "qwen3:32b" in names
        assert "gemma3:12b" in names


def test_v1_models_handles_ollama_unreachable():
    import httpx
    cfg = Config()
    app = create_app(cfg)
    with respx.mock(base_url=cfg.ollama.base_url) as mock:
        mock.get("/api/tags").mock(side_effect=httpx.ConnectError("refused"))
        client = TestClient(app)
        resp = client.get("/v1/models")
        assert resp.status_code == 502
        assert resp.json()["error"]["type"] == "api_error"
