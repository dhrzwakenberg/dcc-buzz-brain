# Buzz Brain integration

The development server listens at `http://127.0.0.1:8765` by default. JSON POST requests use `Content-Type: application/json`. The loopback adapter accepts the matching localhost origin.

## Python

```python
from buzz_brain import Brain, ConversationRequest
from buzz_brain.providers import MockProvider, OllamaProvider

brain = Brain(providers={"mock": MockProvider(), "ollama": OllamaProvider()})
session = brain.new_session()
request = ConversationRequest.parse({
    "message": "Wat betekent NameError?",
    "mode": "debugging",
    "context": {"lesson": "03", "diagnostics": "NameError op regel 3"},
    "settings": {"provider": "ollama", "model": "qwen3.5:2b"},
})
result = brain.respond(session, request, request_id="studio-turn-1")
print(result.reply.message)
brain.reset_session(session, close=True)
```

`respond()` is synchronous. A GUI host should call it on a worker thread and retire stale request IDs when lessons change. `cancel(session, request_id)` is safe from another thread. Disable proactive UI assistance through the host's quiet policy. On student reset call `reset_session(session, close=True)` and clear UI state as part of the same host operation.

## HTTP routes

| Method | Path | Request / result |
| --- | --- | --- |
| `GET` | `/api/health` | Ollama status, mock and local models, character pin and knowledge count |
| `GET` | `/api/runtime` | Loaded model size, VRAM and context length when returned by Ollama |
| `GET` | `/api/benchmark/environment` | Lab host, Ollama version and whether Ollama uses loopback |
| `POST` | `/api/sessions` | `{}` → `session_id` |
| `GET` | `/api/sessions/{session_id}` | Bounded conversation turns and busy state |
| `POST` | `/api/sessions/{session_id}/messages` | `{"id":"<32 lowercase hex characters>","request":{...}}` → response |
| `POST` | `/api/sessions/{session_id}/cancel` | `{"id":"<request id>"}` → cancellation status |
| `POST` | `/api/sessions/{session_id}/reset` | `{"close":true}` to clear and retire, `{}` to clear and reuse |
| `GET` | `/api/knowledge?q=python&lesson=03` | Approved passages with source provenance |
| `POST` | `/api/knowledge/reload` | `{}` → approved passage count |
| `GET` | `/api/personality` | Canonical Lab personality prompt |

Request fields are `message`, `mode`, `language` (`nl` or `en`), `preset` (`balanced`, `calm`, `playful`), `context`, `settings`, `memory_turns` and Lab-only `developer_prompt`. The request context and supported enum values are defined in [models.py](../buzz_brain/models.py). Prefer numeric lesson IDs like `03` or a display name prefixed by that ID. A fresh request defaults to the mock provider.

CPU-first settings default to `cpu_threads: 4`, `gpu_acceleration: false`, `context_window: 2048`, `max_tokens: 160`, `thinking: false` and `timeout_seconds: 120`. A thread count of `0` uses Ollama's automatic selection. GPU acceleration enables Ollama's automatic offload when available. Buzz Brain checks the selected model's thinking capability before enabling it.

A successful result contains `reply` (message, emotion, intensity, gesture and attention), host-owned `coaching` when applicable, `knowledge_references` for excerpts actually sent, and a nullable `fallback` reason. The Ollama schema contains just `message`. Brain builds the complete public reply and can use authored coaching directly. The Lab adapter includes diagnostics such as schema validity, model input and reported timing. Generation failure returns a valid fallback response where possible. Invalid input returns HTTP 400, an expired or closed session returns 404, a cancelled/superseded request returns 409.

The Lab passes an optional `benchmark_phase` in the `/messages` envelope. `cold` checks that the chosen model is unloaded before inference. `warm` records whether the chosen model was resident before inference. `warm-last` also attempts to unload it after recording the measurement. Benchmark mode evaluates model output for cases where the course uses authored coaching, with both answers available separately in Lab diagnostics.

The Ollama model name must match local discovery. No implicit model pull is performed. Send validated model messages to the character as plain text, and use only the existing allowlisted visual methods from the bridge.
