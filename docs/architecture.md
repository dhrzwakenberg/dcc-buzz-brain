# Architecture

| Component | Responsibility |
| --- | --- |
| [DCC Course](https://github.com/dhrzwakenberg/drone-coding-challenge) | Official course, lesson objectives and materials |
| [DCC Buzz](https://github.com/dhrzwakenberg/dcc-buzz) | Rendering, motion, face, speech, autonomy and optional audio |
| DCC Buzz Brain | Provider, prompt, retrieval, response validation, policy and temporary memory |
| [DCC Studio](https://github.com/dhrzwakenberg/dcc-studio) | Editor, Learning Engine, authoritative progress, drone services and safety |

For model-backed replies, `Brain.respond()` selects approved knowledge, constructs the context and validates the provider's JSON. Buzz Brain returns the public reply, host-owned coaching metadata and references to course excerpts actually sent. The Lab's Character Bridge maps validated signals to the pinned component's public API. A future Studio integration can embed the Python package with a Studio-owned bridge or view. The current Lab is a standalone host.

## Decisions

- **Loopback HTTP and Python standard library.** V1 uses bounded dataclasses and an explicit JSON contract. The development environment could run Python 3.12 but could not fetch FastAPI and Pydantic. The standard library also keeps setup and offline runtime small. The thin HTTP adapter is for a single-user development workspace.
- **Compact Ollama replies.** Ollama generates one `message` field. Brain selects emotion, intensity, gesture and attention from the mode, context and tone. Mock and existing custom providers can use the full reply schema. The bridge owns the mapping, variations and fixed targets. Verified celebration is a separate method the trusted host can call.
- **Use authored coaching for protected contexts.** Coaching, reflection and named challenges use fixed learner-facing prompts capped by the host. Ollama generation is skipped for these exchanges in conversation and exercised in the Lab benchmark. Open educational explanation and debugging can use model wording. Presets and canonical prompts are editable within the developer environment. The model has zero tool capabilities.
- **CPU-first benchmark.** The Lab compares identical cases with a fixed inference seed and no chat history. It streams from Ollama for timing, then validates the complete reply. It checks model residency, takes optional host-wide Linux samples and exports per-case data and educator scores.
- **Deterministic retrieval.** Keyword relevance and active lesson/section rank a pinned allowlist. Each excerpt is approved by path and heading and checked against a SHA-256 digest. No embedding service, instructor files or whole-repository index is needed. Available context uses a byte-based estimate before the provider's tokenizer applies its actual context limit.
- **Bounded session state.** Storage is process memory. The Lab retains a default of eight turns with a configurable limit of zero to twenty. Memory supplied to the model uses the same lesson and challenge scope. Idle sessions expire after an hour and the oldest idle session can be evicted at capacity. Cancellation, replacement and reset retire active generations before they can store a turn.
- **Developer inspection stays local.** The HTTP adapter exposes raw model output and prompt context on loopback for trusted development. Studio should use the importable package with diagnostics disabled for its student UI. Serve Studio using its own authenticated boundaries. Student files, credentials, telemetry integration and persistent profiles are outside this package.

## Update the Buzz character pin

The tested character commit is `1d77b64609aaa75440bfe46d16e9383ea7a2fd68`. In a normal Git environment:

1. Fetch the character dependency and check out the reviewed target SHA in `dependencies/dcc-buzz`.
2. Read its public API and verify every bridge mapping and event used by the Lab.
3. Update `EXPECTED_BUZZ` in `buzz_brain/server.py` and the pin in this document. Run HTTP and browser tests.
4. Commit the gitlink and corresponding changes together. The server mounts the local `src/` tree with its original relative paths.

## Update the course pin

`buzz_brain/knowledge_sources.json` pins `10a644272eb9bceeebcfdf3a36752d83e71cd604`. Review the exact sections at the new commit. Check that instructor notes, solution snippets, private identifiers and unrelated material are excluded. Update the manifest's commit, approved IDs, headings and digests from the reviewed UTF-8 section text. Rerun `python -m buzz_brain.import_course PATH`, knowledge tests and benchmark cases affected by the change.

## Optional audio

The Lab's visual speech uses `speak()`, including its own typing and mouth timeline. DCC Studio can supply the DCC Buzz audio adapter to synchronize future local text-to-speech. The adapter and the host can use the existing abort signal when speech is replaced, quiet mode starts or the component is hidden. The Lab starts with audio disabled.
