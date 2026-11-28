"""Local Ollama transport. Closing the active socket interrupts a cancelled request."""

from contextlib import contextmanager
import http.client
import io
import json
from threading import Lock
from time import monotonic, perf_counter
from urllib.parse import urlsplit

from ..models import ReplyText
from ..resources import ResourceSample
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
    reply_format = ReplyText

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
        self.local = target.hostname in ("localhost", "127.0.0.1", "::1")
        self.connection = http.client.HTTPSConnection if target.scheme == "https" else http.client.HTTPConnection
        self._inference_lock = Lock()

    @contextmanager
    def _exchange(self, path, timeout, cancellation, body=None):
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
                yield response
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

    def _call(self, path, timeout, cancellation, body=None):
        with self._exchange(path, timeout, cancellation, body) as response:
            raw = response.read(MAX_RESPONSE + 1)
            cancellation.check()
            if len(raw) > MAX_RESPONSE:
                raise ProviderError("Ollama response exceeded the transport limit.")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ProviderError("Ollama returned an invalid response envelope.")
            return data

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
        return self._generate(settings, messages, schema, cancellation)

    def benchmark(self, settings, messages, schema, cancellation, phase):
        return self._generate(settings, messages, schema, cancellation, phase)

    @contextmanager
    def _exclusive(self, timeout, cancellation):
        deadline = monotonic() + timeout
        while not self._inference_lock.acquire(timeout=0.1):
            cancellation.check()
            if monotonic() >= deadline:
                raise TimeoutError()
        try:
            cancellation.check()
            yield
        finally:
            self._inference_lock.release()

    def _generate(self, settings, messages, schema, cancellation, phase=None):
        # Pulling a model is a separate manual step.
        with self._exclusive(settings.timeout_seconds, cancellation):
            if settings.model not in {item["name"] for item in self._list("/api/tags", cancellation)}:
                raise ProviderError("The selected model is not installed in Ollama.")
            thinking = settings.thinking and self._can_think(settings.model, cancellation)
            return self._chat(settings, messages, schema, cancellation, thinking, phase)

    def _can_think(self, model, cancellation):
        info = self._call("/api/show", 3, cancellation, {"model": model})
        thinking = info.get("thinking")
        if isinstance(thinking, dict) and isinstance(thinking.get("values"), list):
            return any(value is True for value in thinking["values"])
        capabilities = info.get("capabilities")
        return isinstance(capabilities, list) and "thinking" in capabilities

    def _runtime_model(self, model, cancellation):
        return next((item for item in self.loaded_models(cancellation) if item["name"] == model), None)

    def _unload(self, model, cancellation):
        if self._runtime_model(model, cancellation) is None:
            return
        self._call("/api/generate", 5, cancellation, {"model": model, "keep_alive": 0, "stream": False})
        deadline = monotonic() + 5
        while self._runtime_model(model, cancellation) is not None:
            if monotonic() >= deadline:
                raise ProviderError("Ollama did not unload the selected model.")
            cancellation.event.wait(0.1)

    def _chat(self, settings, messages, schema, cancellation, thinking, phase):
        body = {
            "model": settings.model,
            "messages": messages,
            "format": schema,
            "stream": True,
            "think": thinking,
            "options": {
                "temperature": settings.temperature,
                "num_ctx": settings.context_window,
                "num_predict": settings.max_tokens,
                "num_gpu": -1 if settings.gpu_acceleration else 0,
                "num_thread": settings.cpu_threads,
            },
        }
        metrics = {"thinking_enabled": thinking}
        if phase is not None:
            body["keep_alive"] = "5m"
            body["options"]["seed"] = 42
            if phase == "cold":
                self._unload(settings.model, cancellation)
                metrics["model_resident_before"] = False
            else:
                try:
                    metrics["model_resident_before"] = self._runtime_model(settings.model, cancellation) is not None
                except (TimeoutError, ProviderError):
                    metrics["model_resident_before"] = None

        with ResourceSample(phase is not None and self.local) as sample:
            raw, data, timing = self._stream_chat(body, settings.timeout_seconds, cancellation)
        metrics.update(sample.metrics)
        metrics.update(timing)
        metrics.update({
            target: data[source] for source, target in (
                ("prompt_eval_count", "input_tokens"), ("eval_count", "output_tokens"),
                ("total_duration", "provider_duration_ns"), ("load_duration", "load_duration_ns"),
                ("prompt_eval_duration", "prompt_duration_ns"),
                ("eval_duration", "generation_duration_ns"),
            )
            if type(data.get(source)) is int and data[source] >= 0
        })
        if data.get("done_reason") in ("stop", "length"):
            metrics["stop_reason"] = data["done_reason"]
        if metrics.get("generation_duration_ns") and "output_tokens" in metrics:
            metrics["tokens_per_second"] = round(
                metrics["output_tokens"] * 1e9 / metrics["generation_duration_ns"], 2,
            )
        if phase is not None:
            try:
                loaded = self._runtime_model(settings.model, cancellation)
                if loaded:
                    metrics["loaded_model"] = loaded
            except (TimeoutError, ProviderError):
                pass
        if phase == "warm-last":
            try:
                self._unload(settings.model, cancellation)
                metrics["model_released"] = True
            except (TimeoutError, ProviderError):
                metrics["model_released"] = False
        return Generation(raw, metrics)

    def _stream_chat(self, body, timeout, cancellation):
        start = perf_counter()
        total = 0
        chunks = []
        timing = {}
        with self._exchange("/api/chat", timeout, cancellation, body) as response:
            while raw := response.readline(MAX_RESPONSE - total + 1):
                total += len(raw)
                if total > MAX_RESPONSE:
                    raise ProviderError("Ollama response exceeded the transport limit.")
                cancellation.check()
                if not raw.strip():
                    continue
                part = json.loads(raw)
                if not isinstance(part, dict) or part.get("error"):
                    raise ProviderError("Ollama returned an invalid or failed chat response.")
                message = part.get("message", {})
                if not isinstance(message, dict):
                    raise ProviderError("Ollama returned an invalid assistant message.")
                content, thinking = message.get("content", ""), message.get("thinking", "")
                if not isinstance(content, str) or not isinstance(thinking, str):
                    raise ProviderError("Ollama returned an invalid assistant message.")
                elapsed = round((perf_counter() - start) * 1000, 1)
                if thinking or content:
                    timing.setdefault("first_token_ms", elapsed)
                if content:
                    timing.setdefault("first_answer_token_ms", elapsed)
                    chunks.append(content)
                if part.get("done") is True:
                    timing["response_ms"] = elapsed
                    return "".join(chunks), part, timing
        raise ProviderError("Ollama closed the chat stream before completing the response.")

    def loaded_models(self, cancellation=None):
        """Report Ollama's loaded-model footprint, when the server exposes it."""
        return self._list("/api/ps", cancellation)

    def version(self):
        version = self._call("/api/version", 3, Cancellation()).get("version")
        return version if isinstance(version, str) else None
