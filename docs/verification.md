# Verification

Prototype tested on Windows with Python 3.12.8 and Microsoft Edge 158.0.4370.45.

| Check | Result |
| --- | --- |
| `python -m pytest -q` | 27 passed. Covers validation, prompt data boundaries, coaching, stale results, memory, retrieval, local API and Ollama protocol against a test server. |
| `node tests/browser.mjs` with Edge | 6 passed. Covers the canonical Buzz rendering, thinking, speech events, emotional face, resumption of autonomy, cancellation, replacement, quiet mode, theme switching, memory reset, mobile layout and a mock benchmark. |
| `python -m compileall -q buzz_brain` | Passed. |
| `scripts/start.ps1` | Created the virtual environment and started the loopback server. |
| Course import | Seven approved passages exported from course commit `10a644272eb9bceeebcfdf3a36752d83e71cd604` and accepted by the Lab. |

The local Ollama endpoint was unavailable during this run. The browser tests used the mock provider. The HTTP tests used a local test server to verify model listing, structured requests, metrics, timeouts and cancellation. The real Dutch response, model comparison, hardware footprint and Ubuntu launch are pending. This repository is ready for a developer trial with a locally installed model.
