from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Event, Thread

import pytest

from buzz_brain import Brain
from buzz_brain.models import ModelReply, ModelSettings
from buzz_brain.providers import Cancellation, Cancelled, MockProvider, OllamaProvider, ProviderError
from buzz_brain.server import make_server


@contextmanager
def running(server):
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_json(self, payload):
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Length", len(raw))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/api/tags":
            self.send_json({"models": [
                {"name": "qwen3:4b"}, {"name": "example:cloud"},
                {"name": "remote-alias", "remote_host": "https://example.invalid"},
            ]})
        else:
            self.send_json({"models": [{"name": "qwen3:4b", "size": 44, "size_vram": 30}]})

    def do_POST(self):
        assert self.path == "/api/chat"
        assert self.headers.get_content_type() == "application/json"
        self.server.payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.started.set()
        if not self.server.delay:
            self.send_json({
                "message": {"content": json.dumps({
                    "message": "Welke as verandert?", "emotion": "curious", "gesture": "tilt",
                    "intensity": 0.5, "attention": "lesson",
                })},
                "eval_count": 12, "prompt_eval_count": 100, "eval_duration": 500_000_000,
            })
        else:
            self.server.release.wait(5)


@pytest.fixture
def ollama():
    with ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama) as server:
        server.delay = False
        server.started = Event()
        server.release = Event()
        with running(server) as port:
            yield OllamaProvider(f"http://127.0.0.1:{port}"), server
            server.release.set()


def test_ollama_discovery_request_schema_and_metrics(ollama):
    provider, server = ollama
    settings = ModelSettings("ollama", "qwen3:4b")
    assert provider.models() == [{"name": "qwen3:4b"}]
    assert provider.loaded_models()[0]["size_vram"] == 30
    output = provider.generate(settings, [{"role": "user", "content": "A test"}], ModelReply.schema(), Cancellation())
    assert ModelReply.parse(json.loads(output.raw)).emotion == "curious"
    assert server.payload["format"] == ModelReply.schema()
    assert server.payload["options"]["num_ctx"] == 4096
    assert server.payload["think"] is False
    assert output.metrics["tokens_per_second"] == 24
    with pytest.raises(ProviderError, match="not installed"):
        provider.generate(ModelSettings("ollama", "missing"), [], {}, Cancellation())


def test_ollama_timeout_and_transport_cancel(ollama):
    provider, server = ollama
    server.delay = True
    cancellation = Cancellation()
    settings = ModelSettings("ollama", "qwen3:4b", timeout_seconds=1)
    with pytest.raises(TimeoutError):
        provider.generate(settings, [], {}, cancellation)
    server.started.clear()
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor() as pool:
        future = pool.submit(provider.generate, ModelSettings("ollama", "qwen3:4b"), [], {}, cancellation)
        assert server.started.wait(2)
        cancellation.cancel()
        with pytest.raises(Cancelled):
            future.result(2)


def form_request(port, method, path, data=None, headers=None):
    with_client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        request_headers = {"Content-Type": "application/json", **(headers or {})}
        with_client.request(method, path, body=json.dumps(data) if data is not None else None, headers=request_headers)
        response = with_client.getresponse()
        return response.status, response.read()
    finally:
        with_client.close()


def test_lab_http_session_static_and_origin(ollama):
    provider, _ = ollama
    brain = Brain(providers={"mock": MockProvider(delay=0), "ollama": provider})
    character = Path(__file__).resolve().parents[1] / "dependencies/dcc-buzz"
    with make_server(0, brain, character) as server, running(server) as port:
        status, page = form_request(port, "GET", "/")
        assert status == 200 and b"<buzz-assistant" in page
        status, asset = form_request(port, "GET", "/character/src/buzz.js")
        assert status == 200 and b"BuzzAssistant" in asset
        status, _ = form_request(port, "GET", "/lab/../server.py")
        assert status == 404
        status, _ = form_request(port, "POST", "/api/sessions", {}, {"Origin": "http://example.invalid"})
        assert status == 403
        status, data = form_request(port, "POST", "/api/sessions", {})
        assert status == 201
        session = json.loads(data)["session_id"]
        route = f"/api/sessions/{session}"
        status, data = form_request(port, "POST", route + "/messages", {
            "id": "9" * 32, "request": {"message": "Wie ben jij?"},
        })
        assert status == 200 and json.loads(data)["diagnostics"]["schema_valid"]
        status, _ = form_request(port, "POST", route + "/reset", {"close": True})
        assert status == 200
        status, _ = form_request(port, "GET", route)
        assert status == 404
