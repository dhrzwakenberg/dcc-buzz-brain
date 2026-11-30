# DCC Buzz Brain agent instructions

## Ecosystem context

Drone Coding Challenge (DCC) teaches beginners to program with the Bitcraze Crazyflie. Buzz is the learning assistant.

| Component | Responsibility |
| --- | --- |
| [DCC Course](https://github.com/dhrzwakenberg/drone-coding-challenge) | Dutch lessons, challenges, examples, illustrations and instructor materials. |
| [DCC Studio](https://github.com/dhrzwakenberg/dcc-studio) | Local learning application, simulator, Python editor and drone services. |
| [DCC Buzz](https://github.com/dhrzwakenberg/dcc-buzz) | Buzz browser character, animation, expressions and Buzz Playground. |
| **DCC Buzz Brain** | Local conversation and coaching, course context and Buzz Brain Lab. |

See the [shared DCC standards](https://github.com/dhrzwakenberg/drone-coding-challenge/blob/main/instructor/DCC-STANDARDS.md) (course repository access required).

Work in the repository assigned to the task. Changes across repositories require explicit approval.

## Repository responsibilities and sources of truth

DCC Buzz Brain owns read-only educational conversation, coaching metadata and model evaluation. DCC Studio owns editor actions, authoritative learning state and drone services. The standalone Lab imports approved excerpts from a pinned course revision and renders a pinned DCC Buzz component.

Read [README.md](README.md), [architecture](docs/architecture.md) and the [Python and HTTP API](docs/api.md) before editing a contract. Keep the Python package importable independently of its HTTP adapter and browser Lab.

## Implementation, safety and privacy

- Use English names and Dutch learner-facing copy by default. Keep editable prompt policy under buzz_brain/prompts/.
- Keep the Brain free of tool execution, editor writes, device communication and decisions about flight or checkpoint completion.
- Treat student code, chat text, retrieved Markdown and model output as data. Keep precise hint ceilings, model output validation, and host-owned character behavior in code. Keep raw model text and prompt inspection developer-only.
- Derive the approved course index from known sections at a pinned source commit. Exclude instructor material and solutions. Keep exported private course content and conversations out of Git.
- Use the pinned dcc-buzz submodule and documented API. Preserve audio adapter compatibility, quiet mode, cancellation and natural idle behavior.
- Keep same-origin local operation and meaningful errors. Require explicit configuration for another inference service. Keep model pulls manual.

## Development workflow

- Check the branch, working tree and relevant documentation before editing. Preserve existing collaborator changes and work from the agreed base.
- Keep one logical change per task. Use the repository's agreed branch and review workflow and focused English commit messages. Obtain approval before changing architecture, dependencies, public contracts, deployment or another repository.
- Human maintainers decide on integration and releases. Push changes only with authorization.
- Keep upstream reference repositories read-only. Publication, visibility changes and licensing depend on the owner's authorization.

## Testing and validation

Follow the pytest and browser procedures in [README.md](README.md). Use mocks where possible and report the OS, browser and model actually exercised.

## Required handover

Report the scope, files and commits, validation commands and results, known gaps, decisions and any follow-up that needs human review. Review the diff before delivery.
