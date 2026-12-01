# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`long` is a natural-language interface to git: a terminal agent harness where an LLM picks git/`gh` commands and a
safety layer decides which may run unattended. The model never gets a shell. README.md is the user-facing spec;
DESIGN.md is the architecture/safety-model spec. Keep both in sync when behaviour changes (recent commits do this).

## Commands

```bash
uv sync                                   # install deps + dev group from uv.lock
uv sync --extra local                     # also llama-cpp-python (llamacpp backend)
uv run pytest                             # all tests
uv run pytest tests/test_safety.py        # one file
uv run pytest tests/test_agent.py::test_read_runs_without_prompt   # one test
uv run long                               # run the CLI (or ./run.sh, which syncs first)
uv run long --trace "show last commit"    # one-shot with the full trajectory trace
```

No linter or formatter is configured. Python >=3.11; runtime deps are only `httpx` and `rich`.

## Architecture

Flow: `cli.py` (flags + `~/.config/long/config.toml` via `config.py`) → `ui.py` (rich transcript, approval prompt,
slash commands; implements the `Frontend` protocol) → `agent.py` (`Agent`: the model⇄tool loop).

- **Backends** (`llm/`): one method, `chat(messages, tools) -> AssistantTurn(text, tool_calls)`, OpenAI-style dicts,
  so the loop is backend-blind. `openai_compat.py` (any `/v1/chat/completions` server) and `llamacpp.py` (in-process GGUF).
- **Tools the model has:** `git` (argv list), a tiny allow-listed `gh`, and `ls`/`pwd`/`cd` (`fs.py`, pure Python,
  confined to the project root; symlinks resolved first).
- **Safety** (`safety.py`): classifies the parsed argv (never the NL request) into `Risk`
  `READ / MUTATE / DESTRUCTIVE / BLOCKED`. Unknown git subcommands default to MUTATE; read commands with
  file-writing/program-spawning flags are promoted to MUTATE. `gh` is allow-list only; everything else BLOCKED.
- **Modes** (`agent.Mode`): `manual` / `auto` / `plan`. Invariant: no mode auto-approves DESTRUCTIVE or unblocks
  BLOCKED. `plan` runs only READ and returns "not run" results for anything else (and disables stuck-loop nudges).
- **`Agent.run_tool`** is the single execution path: classify → confine → mode → `.gitignore` guard
  (`gitignore.py`) → harness text generation → approval → run. Model tool calls and workflows both go through it.
- **Harness-written text** (`commitmsg.py`): a bare `git commit` or `gh pr create` gets its message/title/body from a
  separate tool-less model call in its own context, inserted into the command before the user approves it. These
  calls go through `Agent.harness_backend` so the trace's trajectory summary counts them separately.
- **Skills** (`skills.py`): markdown + frontmatter (`name`, `description`, `triggers`, `action`, `workflow`) loaded
  from `long/builtin_skills/` → `~/.config/long/skills/` → `<repo>/.long/skills/` (later overrides by name). At most
  one per prompt; its body is appended to the system prompt for that turn only. Project skills are untrusted and need
  a once-per-session approval.
- **Workflows** (`workflows.py`): `workflow: NAME` in a skill makes the agent skip the model loop and call
  `workflows.REGISTRY[NAME](agent)` — a fixed command sequence via `run_tool`, using the model only for text (branch
  slug, commit msg, PR text). Workflows are defined only in code, never in skill files (so an untrusted skill can
  select but not define behaviour). To add one, write the function, register it in `REGISTRY`, and add a skill
  file under `long/builtin_skills/`.
- **Trace**: `Agent._trace(kind, ...)` emits `model / thinking / tool_call / tool_result / answer / harness / summary`
  events through an optional `trace_event` frontend hook. Anything the harness does on its own must be labelled
  `harness` so it isn't mistaken for a model action.
- Git runs with `GIT_TERMINAL_PROMPT=0`, `GIT_PAGER=cat`, `GIT_EDITOR=true`; output is head+tail capped before
  returning to the model.

## Testing conventions

Tests run against real temporary git repos (`tmp_path` + `git init`), with no model server. The agent is driven by a
`FakeBackend` (a scripted list of `AssistantTurn`s; records the messages it saw in `.seen`) and a `FakeUI` (scripted
`Approval` answers; logs events). See the top of `tests/test_agent.py`. `gh` and network calls are stubbed with
`monkeypatch`.
