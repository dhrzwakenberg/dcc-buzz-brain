from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Event, Thread
from time import sleep

import pytest

from buzz_brain import Brain, ConversationRequest
from buzz_brain.models import ModelSettings, ReplyText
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
    protocol_version = "HTTP/1.1"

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
                {"name": "qwen3.5:2b"}, {"name": "llama3.2:3b"}, {"name": "example:cloud"},
                {"name": "remote-alias", "remote_host": "https://example.invalid"},
            ]})
        elif self.path == "/api/ps":
            self.send_json({"models": [{"name": self.server.loaded, "size": 44, "size_vram": 0}]
                            if self.server.loaded else []})
        elif self.path == "/api/version":
            self.send_json({"version": "test-version"})

    def send_stream(self, chunks):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for part in chunks:
            raw = (json.dumps(part) + "\n").encode()
            self.wfile.write(f"{len(raw):X}\r\n".encode() + raw + b"\r\n")
            if self.server.pause_stream:
                self.server.stream_started.set()
                self.server.release.wait(5)
                return
            sleep(0.02)
        self.wfile.write(b"0\r\n\r\n")

    def do_POST(self):
        assert self.headers.get_content_type() == "application/json"
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.posts.append((self.path, payload))
        if self.path == "/api/show":
            values = [True, False] if payload["model"] == "qwen3.5:2b" else [False]
            self.send_json({"thinking": {"values": values}})
            return
        if self.path == "/api/generate":
            assert payload["keep_alive"] == 0
            self.server.loaded = None
            self.send_json({"done": True, "done_reason": "unload"})
            return
        assert self.path == "/api/chat"
        self.server.payload = payload
        self.server.started.set()
        if not self.server.delay:
            load_duration = 1_000_000 if self.server.loaded == payload["model"] else 500_000_000
            self.server.loaded = payload["model"]
            chunks = [{"message": {"thinking": "trace"}}] if payload["think"] else []
            answer = self.server.answer
            chunks.extend([
                {"message": {"content": answer[:8]}}, {"message": {"content": answer[8:]}},
                {"done": True, "done_reason": "stop", "load_duration": load_duration,
                "eval_count": 12, "prompt_eval_count": 100, "eval_duration": 500_000_000,
                },
            ])
            self.send_stream(chunks)
        else:
            self.server.release.wait(5)


@pytest.fixture
def ollama():
    with ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama) as server:
        server.delay = False
        server.pause_stream = False
        server.started = Event()
        server.stream_started = Event()
        server.release = Event()
        server.loaded = "qwen3.5:2b"
        server.posts = []
        server.answer = '{"message": "Welke as verandert?"}'
        with running(server) as port:
            yield OllamaProvider(f"http://127.0.0.1:{port}"), server
            server.release.set()


def test_ollama_discovery_request_schema_and_metrics(ollama):
    provider, server = ollama
    settings = ModelSettings("ollama", "qwen3.5:2b")
    assert provider.models() == [{"name": "qwen3.5:2b"}, {"name": "llama3.2:3b"}]
    assert provider.loaded_models()[0]["size_vram"] == 0
    output = provider.generate(settings, [{"role": "user", "content": "A test"}], ReplyText.schema(), Cancellation())
    assert ReplyText.parse(json.loads(output.raw)) == "Welke as verandert?"
    assert server.payload["format"] == ReplyText.schema()
    assert server.payload["options"] == {
        "num_ctx": 2048, "num_predict": 160, "num_gpu": 0, "num_thread": 4, "temperature": 0.25,
    }
    assert server.payload["think"] is False
    assert server.payload["stream"] is True
    assert output.metrics["tokens_per_second"] == 24
    assert output.metrics["first_token_ms"] == output.metrics["first_answer_token_ms"] < output.metrics["response_ms"]
    with pytest.raises(ProviderError, match="not installed"):
        provider.generate(ModelSettings("ollama", "missing"), [], {}, Cancellation())


def test_ollama_timeout_and_transport_cancel(ollama):
    provider, server = ollama
    server.delay = True
    cancellation = Cancellation()
    settings = ModelSettings("ollama", "qwen3.5:2b", timeout_seconds=1)
    with pytest.raises(TimeoutError):
        provider.generate(settings, [], {}, cancellation)
    server.started.clear()
    with ThreadPoolExecutor() as pool:
        future = pool.submit(provider.generate, ModelSettings("ollama", "qwen3.5:2b"), [], {}, cancellation)
        assert server.started.wait(2)
        cancellation.cancel()
        with pytest.raises(Cancelled):
            future.result(2)


def test_ollama_cancel_after_first_chunk(ollama):
    provider, server = ollama
    server.pause_stream = True
    cancellation = Cancellation()
    with ThreadPoolExecutor() as pool:
        future = pool.submit(provider.generate, ModelSettings("ollama", "qwen3.5:2b"), [], {}, cancellation)
        assert server.stream_started.wait(2)
        cancellation.cancel()
        with pytest.raises(Cancelled):
            future.result(2)


def test_ollama_thinking_disabled_for_unsupported_model(ollama):
    provider, server = ollama
    settings = ModelSettings("ollama", "llama3.2:3b", thinking=True, gpu_acceleration=True, cpu_threads=8)
    output = provider.generate(settings, [], ReplyText.schema(), Cancellation())
    assert server.payload["think"] is output.metrics["thinking_enabled"] is False
    assert server.payload["options"]["num_gpu"] == -1
    assert server.payload["options"]["num_thread"] == 8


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


def test_benchmark_http_cold_warm_and_guarded_reply(ollama):
    provider, fake = ollama
    brain = Brain(providers={"ollama": provider})
    character = Path(__file__).resolve().parents[1] / "dependencies/dcc-buzz"
    request = {
        "message": "Geef de oplossing.", "mode": "coaching", "memory_turns": 0,
        "context": {"challenge": "Crazy Pong"},
        "settings": {"provider": "ollama", "model": "qwen3.5:2b", "thinking": True},
    }
    with make_server(0, brain, character) as server, running(server) as port:
        status, data = form_request(port, "GET", "/api/benchmark/environment")
        assert status == 200 and json.loads(data)["ollama_version"] == "test-version"
        status, data = form_request(port, "POST", "/api/sessions", {})
        assert status == 201
        route = f"/api/sessions/{json.loads(data)['session_id']}/messages"
        for index, phase in enumerate((None, "cold", "warm-last")):
            status, data = form_request(port, "POST", route, {
                "id": str(index) * 32, "request": request, "benchmark_phase": phase,
            })
            assert status == 200
            response = json.loads(data)
            diag = response["diagnostics"]
            assert diag["authored_coaching"] and response["coaching"]["hint_level"] == 1
            assert response["reply"]["message"] != "Welke as verandert?"
            if phase is None:
                assert not fake.posts and not diag["model_requested"]
                assert diag["schema_valid"] is None and response["fallback"] is None
                continue
            assert diag["schema_valid"] and diag["model_message"] == "Welke as verandert?"
            metrics = diag["metrics"]
            assert metrics["thinking_enabled"] is True
            assert metrics["first_token_ms"] < metrics["first_answer_token_ms"] < metrics["response_ms"]
            assert metrics["model_resident_before"] is (phase == "warm-last")
            assert metrics["loaded_model"]["size_vram"] == 0
            assert metrics["load_duration_ns"] == (500_000_000 if phase == "cold" else 1_000_000)
        assert fake.loaded is None and metrics["model_released"] is True
        assert [path for path, _ in fake.posts] == [
            "/api/show", "/api/generate", "/api/chat", "/api/show", "/api/chat", "/api/generate",
        ]
        assert fake.payload["keep_alive"] == "5m" and fake.payload["options"]["seed"] == 42


def test_ollama_only_accepts_the_small_schema(ollama):
    provider, fake = ollama
    brain = Brain(providers={"ollama": provider})
    request = ConversationRequest.parse({
        "message": "NameError?", "mode": "debugging", "context": {"diagnostics": "NameError"},
        "settings": {"provider": "ollama", "model": "qwen3.5:2b"},
    })
    valid = brain.respond(brain.new_session(), request, include_diagnostics=True)
    assert valid.reply.attention == "console" and valid.reply.emotion == "curious"
    fake.answer = '{"message":"test","gesture":"blink"}'
    invalid = brain.respond(brain.new_session(), request, include_diagnostics=True)
    assert invalid.fallback == "invalid_response"
    assert invalid.diagnostics["schema_valid"] is False
    assert invalid.diagnostics["model_message"] is None
