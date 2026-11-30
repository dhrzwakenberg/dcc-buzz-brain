# Roadmap

| Milestone | Status |
| --- | --- |
| Standalone local Lab, pinned character and Python API | Prototype implemented |
| Ollama connection, structured reply and visual lifecycle | Implemented. Local model trial pending |
| Context, memory and approved course retrieval | Implemented for the current pinned snapshot |
| Coaching and model comparison | Fixed ladder and CPU benchmark implemented. Model quality and performance on course laptops are pending |
| Windows and Ubuntu setup | Launchers included. See actual executions in verification.md |

## Before tagging the first stable release

1. Run a Dutch Ollama conversation with `qwen3.5:2b`, then verify it on an Ubuntu 24.04 course laptop with 8 GB RAM.
2. Run the same benchmark cases on the six candidate models on the course laptop. Compare latency, throughput, model footprint, JSON reliability and educator ratings to select the smallest suitable model.
3. Approve passage and hint coverage as additional lessons mature. Add tested draft-to-approved passage updates to the course release workflow.
4. Validate student integration, quiet mode and reset with the DCC Studio team's development environment before using Buzz in a classroom.

## Later

Consider locally generated voice via the existing character adapter, older-memory summarization and a retrieval upgrade when the number of approved passages warrants it.
