# Verification

The CPU benchmark and prototype were tested on Windows with Python 3.12.8, Node 24.22.3 and Microsoft Edge 158.0.4370.45.

| Check | Result |
| --- | --- |
| `python -m pytest -q` | 33 passed. Includes compact reply validation, authored coaching, cold and warm Ollama requests, streamed token timing and cancellation against a test server, and Linux resource calculations with simulated counters. |
| `node tests/browser.mjs` with Edge | 6 passed. Includes rotor animation while Buzz thinks and speaks, chat wait feedback, cancellation, quiet and reduced motion, mobile layout, benchmark defaults, mock case scoring and JSON export. |
| `python -m compileall -q buzz_brain` | Passed. |
| `scripts/start.ps1` | Created the virtual environment and started the loopback server. |
| Course import | Seven approved passages exported from course commit `10a644272eb9bceeebcfdf3a36752d83e71cd604` and accepted by the Lab. |

The local Ollama endpoint was unavailable. The measurements in tests are simulated. The first real `qwen3.5:2b` conversation and the comparison of all six candidates on the Ubuntu 24.04 course laptops are pending.
