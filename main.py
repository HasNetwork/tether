"""CLI entry point for Tether.

Examples:
    python main.py --workspace ./evals/tasks/task_01 "Fix the failing tests"
    python main.py --workspace ./my_repo --provider gemini --model gemini-2.5-flash "Fix bug"
    python main.py --workspace ./my_repo --base-url https://api.groq.com/openai/v1 --model llama-3.3-70b-versatile "Fix bug"
"""

import argparse
from tether.config import Config
from tether.agent import Agent


def parse_args():
    parser = argparse.ArgumentParser(
        description="Tether: a minimal coding-agent harness."
    )
    parser.add_argument(
        "task",
        help="Task instruction for the agent (e.g. 'Fix the failing tests').",
    )
    parser.add_argument(
        "--workspace",
        default=".",
        help="Path to the target workspace directory.",
    )
    parser.add_argument(
        "--provider",
        default=None,
        help="Provider preset: ollama, gemini, groq, or openai.",
    )
    parser.add_argument(
        "--base-url",
        default=None,
        help="Custom OpenAI-compatible API base URL (overrides .env and preset).",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="API key for the provider (overrides .env).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Model name (default from .env, e.g. gemma4:12b).",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=None,
        help="Maximum agent steps before stopping (default: 20).",
    )
    parser.add_argument(
        "--max-tool-chars",
        type=int,
        default=None,
        help="Max characters kept per tool output; 0 disables truncation (default: 4000).",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Disable automatic pytest verification after the model finishes.",
    )
    parser.add_argument(
        "--no-agents-md",
        action="store_true",
        help="Do not load AGENTS.md into the system prompt.",
    )
    parser.add_argument(
        "--allow-test-edits",
        action="store_true",
        help="Allow the agent to edit test files (blocked by default).",
    )
    parser.add_argument(
        "--label",
        default="",
        help="Optional label for the trace filename.",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    cfg = Config(
        workspace=args.workspace,
        provider=args.provider,
        base_url=args.base_url,
        api_key=args.api_key,
        model=args.model,
        max_steps=args.max_steps,
        max_tool_chars=args.max_tool_chars,
        verify=not args.no_verify,
        use_agents_md=not args.no_agents_md,
        protect_tests=not args.allow_test_edits,
        run_label=args.label,
    )

    print(f"Tether starting | model={cfg.model} | url={cfg.base_url}")
    print(f"Workspace: {cfg.workspace}")
    print("-" * 60)

    agent = Agent(cfg)
    result = agent.run(args.task, verbose=True)

    print("-" * 60)
    print(f"Status:   {result['stopped_reason']}")
    print(f"Steps:    {result['steps']} | Tokens: {result['total_tokens']} | Denied: {result['denied_calls']}")
    print(f"Trace:    {result['trace_file']}")
    print(f"Answer:\n{result['final_answer']}")


if __name__ == "__main__":
    main()
