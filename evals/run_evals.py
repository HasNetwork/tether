"""Evaluation runner for Tether.

Runs all tasks in evals/tasks/ across multiple harness configurations
using the same model, grades every run with pytest, and prints a comparison table.

Usage:
    python evals/run_evals.py
    python evals/run_evals.py --limit 3 --configs baseline,+verify
    python evals/run_evals.py --provider gemini --model gemini-2.5-flash
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone

# Make sure the repo root is on sys.path when running as `python evals/run_evals.py`
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tether.agent import Agent
from tether.config import Config
from tether.verify import run_pytest


# The four ablation configs from HARNESS_BUILD_GUIDE.md
EVAL_CONFIGS = {
    "baseline": {
        "verify": False,
        "max_tool_chars": 0,
        "use_agents_md": False,
    },
    "+verify": {
        "verify": True,
        "max_tool_chars": 0,
        "use_agents_md": False,
    },
    "+verify+trunc": {
        "verify": True,
        "max_tool_chars": 4000,
        "use_agents_md": False,
    },
    "+verify+trunc+agents": {
        "verify": True,
        "max_tool_chars": 4000,
        "use_agents_md": True,
    },
}


def discover_tasks(tasks_dir, limit=None):
    """Return sorted list of task directory paths inside evals/tasks/."""
    task_dirs = []
    for name in sorted(os.listdir(tasks_dir)):
        full = os.path.join(tasks_dir, name)
        if os.path.isdir(full) and os.path.isfile(os.path.join(full, "task.md")):
            task_dirs.append(full)
    if limit:
        task_dirs = task_dirs[:limit]
    return task_dirs


def run_single_task(task_dir, config_name, config_flags, args):
    """Copy task to a fresh temp folder, run Tether, and grade with pytest."""
    task_name = os.path.basename(task_dir)
    with open(os.path.join(task_dir, "task.md"), "r", encoding="utf-8") as f:
        prompt = f.read().strip()

    with tempfile.TemporaryDirectory(prefix=f"tether_{task_name}_") as tmp_dir:
        work_dir = os.path.join(tmp_dir, "repo")
        shutil.copytree(task_dir, work_dir)

        cfg = Config(
            workspace=work_dir,
            provider=args.provider,
            base_url=args.base_url,
            api_key=args.api_key,
            model=args.model,
            max_steps=args.max_steps,
            max_tool_chars=config_flags["max_tool_chars"],
            verify=config_flags["verify"],
            use_agents_md=config_flags["use_agents_md"],
            protect_tests=True,
            trace_dir=os.path.join(REPO_ROOT, "traces"),
            run_label=f"eval_{config_name}_{task_name}",
        )

        agent = Agent(cfg)
        summary = agent.run(prompt, verbose=args.verbose)

        # Always grade independently with pytest at the end
        passed, _ = run_pytest(work_dir)
        return {
            "task": task_name,
            "config": config_name,
            "passed": passed,
            "steps": summary["steps"],
            "tokens": summary["total_tokens"],
            "denied": summary["denied_calls"],
            "stopped_reason": summary["stopped_reason"],
            "trace_file": summary["trace_file"],
        }


def print_results_table(all_results, config_names, total_tasks):
    """Print a clean Markdown table summarizing metrics per config."""
    print("\n## Evaluation Results\n")
    print("| Config | Pass rate | Avg steps | Avg tokens | Denied calls |")
    print("|--------|-----------|-----------|------------|--------------|")

    for name in config_names:
        rows = [r for r in all_results if r["config"] == name]
        if not rows:
            continue
        passed = sum(1 for r in rows if r["passed"])
        avg_steps = sum(r["steps"] for r in rows) / len(rows)
        avg_tokens = sum(r["tokens"] for r in rows) / len(rows)
        total_denied = sum(r["denied"] for r in rows)
        print(
            f"| {name} | {passed}/{len(rows)} | {avg_steps:.1f} | {avg_tokens:.0f} | {total_denied} |"
        )


def main():
    parser = argparse.ArgumentParser(description="Run Tether evaluation suite.")
    parser.add_argument(
        "--configs",
        default="baseline,+verify,+verify+trunc,+verify+trunc+agents",
        help="Comma-separated list of configs to run.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Run only first N tasks.")
    parser.add_argument("--runs", type=int, default=1, help="Repetitions per task/config.")
    parser.add_argument("--max-steps", type=int, default=15, help="Max steps per task.")
    parser.add_argument("--provider", default=None, help="Provider preset.")
    parser.add_argument("--base-url", default=None, help="Custom OpenAI-compatible URL.")
    parser.add_argument("--api-key", default=None, help="Custom API key.")
    parser.add_argument("--model", default=None, help="Model name.")
    parser.add_argument("--verbose", action="store_true", help="Print every tool step.")
    args = parser.parse_args()

    tasks_dir = os.path.join(REPO_ROOT, "evals", "tasks")
    task_dirs = discover_tasks(tasks_dir, limit=args.limit)
    config_names = [c.strip() for c in args.configs.split(",") if c.strip()]

    for name in config_names:
        if name not in EVAL_CONFIGS:
            raise ValueError(f"Unknown config '{name}'. Choose from: {list(EVAL_CONFIGS.keys())}")

    print(f"Found {len(task_dirs)} tasks. Running configs: {', '.join(config_names)}")
    all_results = []

    for config_name in config_names:
        flags = EVAL_CONFIGS[config_name]
        print(f"\n--- Config: {config_name} ---")
        for run_idx in range(1, args.runs + 1):
            for task_dir in task_dirs:
                task_name = os.path.basename(task_dir)
                res = run_single_task(task_dir, config_name, flags, args)
                res["run"] = run_idx
                all_results.append(res)
                status = "PASS" if res["passed"] else "FAIL"
                print(
                    f"  [{status}] {task_name} (run {run_idx}) | "
                    f"steps={res['steps']} tokens={res['tokens']} denied={res['denied']} "
                    f"reason={res['stopped_reason']}"
                )

    print_results_table(all_results, config_names, len(task_dirs))

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = os.path.join(REPO_ROOT, "evals", f"results_{stamp}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=2)
    print(f"\nSaved detailed results to {out_path}")


if __name__ == "__main__":
    main()
