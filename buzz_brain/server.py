"""Loopback HTTP adapter and static Lab assets. Run with python -m buzz_brain.server."""

import argparse
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from mimetypes import guess_type
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

from .brain import Brain
from .context import canonical_prompt
from .knowledge import KnowledgeIndex, approved_sources
from .models import ConversationRequest, object_data
from .providers import Cancelled, MockProvider, OllamaProvider, ProviderError
from .resources import host_info


PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parent
MAX_BODY = 96_000
IDENTIFIER = re.compile(r"[0-9a-f]{32}")
SESSION_PATH = re.compile(r"/api/sessions/([0-9a-f]{32})(?:/(messages|cancel|reset))?")
EXPECTED_BUZZ = "1d77b64609aaa75440bfe46d16e9383ea7a2fd68"


def make_brain(ollama_url, snapshot):
    return Brain(
        providers={"mock": MockProvider(), "ollama": OllamaProvider(ollama_url)},
        knowledge=KnowledgeIndex(snapshot),
    )


class LabHandler(BaseHTTPRequestHandler):
    timeout = 5

    def __init__(self, *args, brain, character, **kwargs):
        self.brain = brain
        self.character = character
        super().__init__(*args, **kwargs)

    def log_message(self, *_):
        # Conversation input, session IDs and knowledge search terms stay out of server logs.
        pass

    def _send(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _json(self, value, status=HTTPStatus.OK):
        self._send(status, json.dumps(value).encode(), "application/json; charset=utf-8")

    def _valid_origin(self):
        port = self.server.server_port
        names = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            names.update(("127.0.0.1", "localhost"))
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        return host in names and (origin is None or origin == f"http://{host}")

    def _body(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Content-Type must be application/json.")
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= MAX_BODY:
            raise ValueError("Invalid request size.")
        return json.loads(self.rfile.read(size))

    def _file(self, root, path):
        target = (root / path).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            self._json({"error": "Bestand niet gevonden."}, HTTPStatus.NOT_FOUND)
            return
        mime = "text/javascript" if target.suffix == ".js" else guess_type(target.name)[0]
        self._send(HTTPStatus.OK, target.read_bytes(), mime or "application/octet-stream")

    def _health(self):
        try:
            models = self.brain.providers["ollama"].models()
            ollama = {"available": True, "models": models}
        except (TimeoutError, ProviderError) as error:
            ollama = {"available": False, "models": [], "error": str(error) or "Ollama antwoordt niet."}
        self._json({
            "ollama": ollama,
            "mock": {"available": True, "models": self.brain.providers["mock"].models()},
            "character_ready": (self.character / "src/buzz.js").is_file(),
            "character_version": EXPECTED_BUZZ,
            "knowledge_count": len(self.brain.knowledge.passages),
        })

    def do_GET(self):
        if not self._valid_origin():
            self._json({"error": "Gebruik de lokale Lab-URL."}, HTTPStatus.FORBIDDEN)
            return
        url = urlsplit(self.path)
        route = unquote(url.path)
        session = SESSION_PATH.fullmatch(route)
        if route == "/api/health":
            self._health()
        elif route == "/api/personality":
            self._json({"canonical": canonical_prompt()})
        elif route == "/api/knowledge":
            filters = parse_qs(url.query)
            matches = self.brain.knowledge.search(
                filters.get("q", [""])[0][:300], lesson=filters.get("lesson", [""])[0][:120], limit=30,
            )
            self._json({
                "version": approved_sources()[0],
                "passages": [{**item.source(), "text": item.text} for item in matches],
            })
        elif route == "/api/runtime":
            try:
                self._json({"loaded_models": self.brain.providers["ollama"].loaded_models()})
            except (TimeoutError, ProviderError):
                self._json({"loaded_models": None})
        elif route == "/api/benchmark/environment":
            ollama = self.brain.providers["ollama"]
            try:
                version = ollama.version()
            except (TimeoutError, ProviderError):
                version = None
            self._json({"lab_host": host_info(), "ollama_version": version, "ollama_loopback": ollama.local})
        elif session and not session[2]:
            try:
                self._json(self.brain.sessions.inspect(session[1]))
            except KeyError:
                self._json({"error": "Sessie verlopen."}, HTTPStatus.NOT_FOUND)
        elif route == "/":
            self._file(PACKAGE / "lab", "index.html")
        elif route.startswith("/lab/"):
            self._file(PACKAGE / "lab", route[5:])
        elif route.startswith("/character/src/"):
            self._file(self.character / "src", route[15:])
        else:
            self._json({"error": "Route niet gevonden."}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if not self._valid_origin():
            length = self.headers.get("Content-Length", "")
            if length.isascii() and length.isdecimal() and len(length) <= 5 and int(length) <= MAX_BODY:
                try:
                    self.rfile.read(int(length))
                except OSError:
                    pass
            self._json({"error": "Gebruik de lokale Lab-URL."}, HTTPStatus.FORBIDDEN)
            return
        route = urlsplit(self.path).path
        try:
            data = self._body()
            if route == "/api/sessions":
                object_data(data, ())
                self._json({"session_id": self.brain.new_session()}, HTTPStatus.CREATED)
            elif route == "/api/knowledge/reload":
                object_data(data, ())
                self._json({"count": self.brain.knowledge.reload()})
            elif match := SESSION_PATH.fullmatch(route):
                self._session_action(match[1], match[2], data)
            else:
                self._json({"error": "Route niet gevonden."}, HTTPStatus.NOT_FOUND)
        except Cancelled:
            self._json({"error": "Aanvraag gestopt of vervangen."}, HTTPStatus.CONFLICT)
        except KeyError:
            self._json({"error": "Sessie verlopen."}, HTTPStatus.NOT_FOUND)
        except OverflowError:
            self._json({"error": "De sessies zijn bezet. Probeer het zo opnieuw."}, HTTPStatus.SERVICE_UNAVAILABLE)
        except (ValueError, RecursionError, TimeoutError, OSError) as error:
            self._json({"error": str(error)[:250]}, HTTPStatus.BAD_REQUEST)

    def _session_action(self, session_id, action, data):
        if action == "reset":
            object_data(data, ("close",))
            if type(data.get("close", False)) is not bool:
                raise ValueError("close must be a boolean.")
            self.brain.reset_session(session_id, close=data.get("close", False))
            self._json({"cleared": True})
            return
        if action not in ("messages", "cancel"):
            self._json({"error": "Route niet gevonden."}, HTTPStatus.NOT_FOUND)
            return

        object_data(data, ("id", "request", "benchmark_phase") if action == "messages" else ("id",))
        request_id = data.get("id", "")
        if not isinstance(request_id, str) or not IDENTIFIER.fullmatch(request_id):
            raise ValueError("Expected a 32-character request ID.")
        if action == "cancel":
            self._json({"cancelled": self.brain.cancel(session_id, request_id)})
        else:
            request = ConversationRequest.parse(data.get("request"), allow_developer=True)
            result = self.brain.respond(session_id, request, request_id=request_id, include_diagnostics=True,
                                        benchmark_phase=data.get("benchmark_phase"))
            self._json(result.to_dict())


def make_server(port, brain, character):
    handler = partial(LabHandler, brain=brain, character=Path(character).resolve())
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def main():
    parser = argparse.ArgumentParser(description="Run Buzz Brain Lab on loopback.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--character-dir", type=Path,
                        default=os.getenv("BUZZ_CHARACTER_DIR", ROOT / "dependencies/dcc-buzz"))
    parser.add_argument("--knowledge", type=Path, default=os.getenv("BUZZ_KNOWLEDGE", ROOT / "config/knowledge.json"))
    parser.add_argument("--ollama-url", default=os.getenv("BUZZ_OLLAMA_URL", "http://127.0.0.1:11434"))
    args = parser.parse_args()
    if not (args.character_dir / "src/buzz.js").is_file():
        parser.exit(1, "Buzz character unavailable. Initialize the dependencies/dcc-buzz submodule.\n")
    try:
        brain = make_brain(args.ollama_url, args.knowledge)
        server = make_server(args.port, brain, args.character_dir)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Buzz Brain Lab could not start: {error}\n")
    with server:
        print(f"Buzz Brain Lab · http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
