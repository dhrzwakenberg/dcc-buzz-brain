"""Local Ollama transport. Closing the active socket interrupts a cancelled request."""

import http.client
import io
import json
from time import monotonic
from urllib.parse import urlsplit

from .base import Cancellation, Generation, ProviderError


MAX_RESPONSE = 512 * 1024


class _CancellableReader(io.RawIOBase):
    def __init__(self, transport, deadline, cancellation):
        self.transport = transport
        self.deadline = deadline
        self.cancellation = cancellation
        # Keep the socket alive across HTTPConnection's close-on-response handling.
        self.owner = transport.makefile("rb", buffering=0)

    def makefile(self, _mode):
        return io.BufferedReader(self)

    def readable(self):
        return True

    def readinto(self, buffer):
        while True:
            self.cancellation.check()
            remaining = self.deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError()
            self.transport.settimeout(min(0.15, remaining))
            try:
                return self.transport.recv_into(buffer)
            except TimeoutError:
                # Poll the underlying socket, so a poll timeout never marks the HTTP reader failed.
                continue

    def close(self):
        self.owner.close()
        super().close()


class OllamaProvider:
    def __init__(self, url="http://127.0.0.1:11434"):
        try:
            target = urlsplit(url)
            port = target.port
        except ValueError as error:
            raise ValueError("Invalid Ollama URL.") from error
        if (target.scheme not in ("http", "https") or not target.hostname or target.username
                or target.password or target.path not in ("", "/") or target.query or target.fragment):
            raise ValueError("Ollama URL must be an HTTP(S) origin.")
        self.host = target.hostname
        self.port = port
        self.connection = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection

    def _call(self, path, timeout, cancellation, body=None):
        cancellation.check()
        deadline = monotonic() + timeout
        connection = self.connection(self.host, self.port, timeout=min(3, timeout))
        reader = None

        try:
            connection.connect()
            cancellation.check()
            connection.request(
                "GET" if body is None else "POST",
                path,
                body=None if body is None else json.dumps(body, ensure_ascii=False).encode(),
                headers={"Content-Type": "application/json"} if body is not None else {},
            )
            reader = _CancellableReader(connection.sock, deadline, cancellation)
            connection.response_class = lambda _, **options: http.client.HTTPResponse(reader, **options)
            with connection.getresponse() as response:
                if response.status != 200:
                    raise ProviderError(f"Ollama returned HTTP {response.status}.")
                raw = response.read(MAX_RESPONSE + 1)
            cancellation.check()
            if len(raw) > MAX_RESPONSE:
                raise ProviderError("Ollama response exceeded the transport limit.")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ProviderError("Ollama returned an invalid response envelope.")
            return data
        except TimeoutError:
            cancellation.check()
            raise
        except (OSError, http.client.HTTPException, ValueError) as error:
            cancellation.check()
            raise ProviderError("Ollama could not be reached or returned unreadable data.") from error
        finally:
            if reader is not None:
                reader.close()
            connection.close()

    def _list(self, path, cancellation=None):
        data = self._call(path, 3, cancellation or Cancellation())
        models = data.get("models")
        if not isinstance(models, list):
            raise ProviderError("Ollama returned an invalid model list.")
        return [
            {key: item[key] for key in ("name", "size", "size_vram", "digest", "context_length") if key in item}
            for item in models if isinstance(item, dict) and isinstance(item.get("name"), str)
            and not item.get("remote_host") and not item.get("remote_model")
            and not item["name"].endswith(("-cloud", ":cloud"))
        ]

    def models(self):
        return self._list("/api/tags")

    def generate(self, settings, messages, schema, cancellation):
        # Local or explicitly configured Ollama server only. Pulling a model is a separate manual step.
        if settings.model not in {item["name"] for item in self._list("/api/tags", cancellation)}:
            raise ProviderError("The selected model is not installed in Ollama.")

        data = self._call("/api/chat", settings.timeout_seconds, cancellation, {
            "model": settings.model,
            "messages": messages,
            "format": schema,
            "stream": False,
            "think": False,
            "options": {
                "temperature": settings.temperature,
                "num_ctx": settings.context_window,
                "num_predict": settings.max_tokens,
            },
        })
        message = data.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ProviderError("Ollama returned no assistant message.")
        metrics = {
            target: data[source] for source, target in (
                ("prompt_eval_count", "input_tokens"), ("eval_count", "output_tokens"),
                ("total_duration", "provider_duration_ns"), ("load_duration", "load_duration_ns"),
                ("eval_duration", "generation_duration_ns"),
            )
            if type(data.get(source)) is int and data[source] >= 0
        }
        if metrics.get("generation_duration_ns") and "output_tokens" in metrics:
            metrics["tokens_per_second"] = round(
                metrics["output_tokens"] * 1e9 / metrics["generation_duration_ns"], 2,
            )
        return Generation(message["content"], metrics)

    def loaded_models(self):
        """Report Ollama's loaded-model footprint, when the server exposes it."""
        return self._list("/api/ps")
