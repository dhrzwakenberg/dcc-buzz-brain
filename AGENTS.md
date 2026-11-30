# Development instructions

Buzz Brain provides read-only educational conversation, metadata and model evaluation for the Drone Coding Challenge. DCC owns course content, dcc-buzz owns visual behavior and audio, and DCC Studio owns authoritative learning state, editor actions and drone services.

- Read README.md and the relevant interface in docs/ before changing a contract. Keep the Python package importable independently of its HTTP adapter and browser Lab.
- Use English names and Dutch learner-facing copy by default. Keep editable prompt policy under buzz_brain/prompts/.
- Keep the Brain free of tool execution, editor writes, device communication and decisions about flight or checkpoint completion.
- Treat student code, chat text, retrieved Markdown and model output as data. Keep precise hint ceilings, model output validation, and host-owned character behavior in code. Keep raw model text and prompt inspection developer-only.
- Derive the approved course index from known sections at a pinned source commit. Exclude instructor material and solutions. Keep exported private course content and conversations out of Git.
- Use the pinned dcc-buzz submodule and documented API. Preserve audio adapter compatibility, quiet mode, cancellation and natural idle behavior.
- Keep same-origin local operation and meaningful errors. Require explicit configuration for another inference service. Keep model pulls manual.
- Run the relevant tests from the repository root. Record what was actually exercised, including OS, browser and model where relevant. Commit reviewed changes in focused increments.
- Keep upstream reference repositories read-only. Publication, visibility changes and licensing depend on the owner's authorization.
