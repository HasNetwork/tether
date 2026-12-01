# Tether

A from-scratch coding-agent harness exploring how verification, permission guardrails, and context limits change agent reliability.

Built with plain Python (`openai`, `python-dotenv`, `pytest`) — no agent frameworks (no LangChain, CrewAI, or AutoGen). Defaults to local Ollama (`gemma4:12b`) and supports any OpenAI-compatible endpoint (Gemini, Groq, OpenAI) via `.env` or CLI flags.

---

## Architecture

```
                         ┌───────────────────────────┐
                         │   System Prompt + Task    │
                         │  (+ optional AGENTS.md)   │
                         └─────────────┬─────────────┘
                                       ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                           Agent Loop (agent.py)                         │
│                                                                         │
│   LLM Call (OpenAI SDK) ──► tool_calls?                                 │
│        ▲                       │                                        │
│        │          ┌────────────┴────────────┐                           │
│        │         YES                       NO                           │
│        │          │                         │                           │
│        │          ▼                         ▼                           │
│        │    Loop Detector          Verification (verify.py)             │
│        │          │                runs pytest in workspace             │
│        │          ▼                    │            │                   │
│        │   Policy Gate (policy.py)   PASS         FAIL (retries left)   │
│        │   allowlist + workspace       │            │                   │
│        │   sandbox + read-only tests   ▼            │                   │
│        │          │                  Done           │                   │
│        │     ┌────┴────┐                            │                   │
│        │  ALLOWED   DENIED                          │                   │
│        │     │         │                            │                   │
│        │     ▼         ▼                            │                   │
│        │  Tools   "DENIED: <reason>"                │                   │
│        │ (tools.py)    │                            │                   │
│        │     └────┬────┘                            │                   │
│        │          ▼                                 │                   │
│        │   Tail Truncation (context.py)             │                   │
│        │          │                                 │                   │
│        │          ▼                                 │                   │
│        │   JSONL Trace (trace.py)                   │                   │
│        │          │                                 │                   │
│        └──────────┴─────────────────────────────────┘                   │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Quick Start

### 1. Setup

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

### 2. Configure a Model Provider (`.env`)

Tether uses the official `openai` SDK with a swappable `LLM_BASE_URL`:

| Provider | `LLM_BASE_URL` | Example `LLM_MODEL` |
|----------|----------------|---------------------|
| **Ollama (default)** | `http://localhost:11434/v1` | `gemma4:12b` |
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai/` | `gemini-2.5-flash` |
| **Groq** | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini` |

See `.env.example` for all environment variables.

### 3. Run Tether on a Workspace

```bash
# Default (Ollama gemma4:12b)
python main.py --workspace ./evals/tasks/task_01_off_by_one "Fix the failing pagination tests"

# Swap to a cloud provider on the fly
python main.py --workspace ./my_repo --provider gemini --model gemini-2.5-flash "Fix the failing tests"
python main.py --workspace ./my_repo --base-url https://api.groq.com/openai/v1 --model llama-3.3-70b-versatile "Fix bug"
```

### 4. Run Unit Tests & Evals

```bash
# Deterministic harness unit tests (no LLM required)
pytest tests/test_harness.py -v

# Full 10-task ablation eval suite
python evals/run_evals.py

# Quick 2-task smoke eval
python evals/run_evals.py --limit 2 --configs baseline,+verify+trunc+agents --verbose
```

---

## Eval Results

Initial smoke eval on local **Ollama `gemma4:12b`** (`task_01_off_by_one` and `task_02_wrong_import`, `max_steps=10`, 1 run each; full 10-task x 3-run ablation in progress):

| Config | Pass rate | Avg steps | Avg tokens | Denied calls |
|--------|-----------|-----------|------------|--------------|
| `baseline` | 2/2 | 8.5 | 10,941 | 0 |
| `+verify+trunc+agents` | 2/2 | 8.0 | 11,564 | 0 |

**Interpretation:** On the 2-task smoke run, both configs solved the bugs, but `+verify+trunc+agents` finished `task_01_off_by_one` in fewer steps (6 vs 7) and fewer tokens (7,983 vs 9,045) because `AGENTS.md` nudged the model to run `pytest` early instead of reading unnecessary files. On `task_02_wrong_import`, `baseline` burned its entire 10-step budget re-reading files after fixing the bug, while `+verify+trunc+agents` surfaced a real bug in our own loop detector (detailed below).

---

## Design Decisions

1. **Return `DENIED: <reason>` instead of crashing.** When the policy blocks a command or path, the model receives the denial as a tool result so it can adapt its plan rather than aborting the entire run.
2. **Keep the tail when truncating tool outputs (`context.py`).** Large outputs are trimmed to the last `max_tool_chars` (default 4,000) with a `[TRUNCATED]` header. Keeping the tail preserves Python tracebacks and `pytest` failure summaries, which appear at the end.
3. **Harness-owned verification (`verify.py`).** Instead of trusting the model's claim that it is "done", the harness runs `python -B -m pytest -q` itself and feeds failure output back into the conversation for up to `verify_retries` (default 3) rounds.
4. **Read-only test files (`policy.py`).** A common coding-agent failure mode is editing the test assertions to make `pytest` green. `Policy(protect_tests=True)` blocks `write_file` on `test_*.py`, `*_test.py`, and `tests/*.py` by default.
5. **Allowlist + operator blocking for `run_bash`.** Only explicitly allowlisted commands (`python`, `pytest`, `ls`, `cat`, `grep`, etc.) are permitted, shell chaining (`&&`, `;`, `|`, `$(`, `>`) is blocked, and `subprocess.run(..., shell=False)` is used with a 30-second timeout.
6. **JSONL tracing (`trace.py`).** Every tool call, verification check, and run summary is appended to `traces/<run_id>.jsonl` with latency and token usage so failures can be audited step by step.

---

## Real Failure Analysis (from Traces)

1. **False-positive loop detection on `pytest` (`traces/example_loop_bug_task02.jsonl`):**
   - *What happened:* On `task_02_wrong_import` (two bugs: wrong module name + wrong function name), the model ran `pytest`, fixed the module name, ran `pytest` again, fixed the function name, and tried to run `pytest` a 3rd time to verify. Our first loop detector counted *total* identical `(tool, args)` calls across the whole run, so it warned on call #3 and killed the run on call #4 even though the model had edited code in between.
   - *Fix:* Changed loop detection in `tether/agent.py` to count **consecutive** identical `(tool, args)` calls instead of cumulative calls across the run. Running `pytest` after a `write_file` is progress, not a loop.
2. **Stale `.pyc` bytecode during rapid edit-and-verify cycles:**
   - *What happened:* When `write_file` overwrote a `.py` file and `verify.py` ran `pytest` within the same second, Python could occasionally reuse cached `.pyc` bytecode from the first test run.
   - *Fix:* Run `pytest` with `python -B -m pytest` to disable `.pyc` writes during verification.
3. **Cross-platform tool drift (Linux commands on Windows):**
   - *What happened:* Models trained on Linux transcripts routinely call `ls`, `cat`, or `pwd` inside `run_bash`, which fail on Windows.
   - *Fix:* Handled `ls`, `cat`, and `pwd` natively inside `Toolkit.run_bash` on Windows, and routed `python`/`pytest` through `sys.executable` so the active `.venv` is always used.

---

## Comparison with Real Harnesses

- **Claude Code:** Uses `CLAUDE.md` for persistent repo instructions (Tether mirrors this with `AGENTS.md`), layered permission rules (allow/ask/deny), lifecycle hooks for automated checks, context compaction for long sessions, and isolated subagents for parallel/narrow tasks.
- **mini-swe-agent:** Deliberately strips the harness down to a minimal bash-only loop with strict step/cost limits and clean trajectory logging, demonstrating how far a simple loop + good prompting goes when paired with strong models.
- **Tether** sits in between: minimal and readable enough to inspect every line, while adding structured tools, a workspace permission gate, read-only test protection, loop detection, and an automated `pytest` verification loop.

---

## Limitations

- **No OS/container sandbox:** `Policy` enforces path containment and command allowlisting at the Python layer, not inside Docker or a VM. It is designed to prevent accidental damage, not to contain a malicious adversary.
- **Small eval set:** 10 synthetic single/two-file Python tasks; full multi-run statistical evaluation across all 4 configs is still in progress.
- **No context compaction yet:** Tool outputs are truncated per step, but older conversation turns are not yet summarized when approaching small context limits.

---

## Repo Layout

```
tether/
├── tether/
│   ├── agent.py        # Core LLM <-> tool loop, loop detection, verification feedback
│   ├── config.py       # .env loader + swappable provider presets (Ollama, Gemini, Groq, OpenAI)
│   ├── context.py      # Tail truncation for tool outputs
│   ├── policy.py       # Workspace containment, command allowlist, read-only test gate
│   ├── tools.py        # read_file, write_file, list_dir, run_bash + OpenAI JSON schemas
│   ├── trace.py        # JSONL step & summary logger
│   └── verify.py       # Automatic pytest verification runner
├── evals/
│   ├── tasks/          # 10 small buggy Python repos (task_01 .. task_10)
│   └── run_evals.py    # Runs tasks across ablation configs and prints results table
├── tests/
│   └── test_harness.py # Unit tests for policy, tools, truncation, tracing, and loop logic
├── traces/             # Gitignored, except 2 example JSONL traces
├── AGENTS.md           # Workspace rules loaded into system prompt
├── main.py             # CLI entry point
├── .env.example        # Provider & budget configuration template
└── requirements.txt    # openai, python-dotenv, pytest
```

---

## AI Disclosure

Built with AI coding-agent assistance; architecture decisions, verification tests, trace analysis, and eval design were reviewed and validated line by line.
