"""Core coding-agent loop for Tether.

Loop overview:
  1. Send conversation messages + tool schemas to the LLM.
  2. If the model returns no tool calls:
     - If verification is enabled, run pytest in the workspace.
     - If pytest fails and retries remain, feed the failure output back to the model.
     - Otherwise return the model's final answer.
  3. If the model returns tool calls:
     - Check loop detection (stop repeated identical tool calls).
     - Check Policy (deny unsafe commands / out-of-workspace paths / test edits).
     - Execute allowed tools, truncate output, log to JSONL trace, append result.
  4. Repeat until done or max_steps budget is reached.
"""

import json
import time
from openai import OpenAI

from tether.context import truncate_text
from tether.policy import Policy
from tether.tools import TOOL_SCHEMAS, Toolkit
from tether.trace import TraceLogger
from tether.verify import run_pytest


BASE_SYSTEM_PROMPT = (
    "You are Tether, a careful coding agent working inside a local workspace.\n"
    "Use the provided tools (list_dir, read_file, write_file, run_bash) to inspect "
    "the codebase, fix the issue, and run pytest to verify your changes.\n"
    "Do not guess file contents—read files before editing them.\n"
    "When all tests pass, respond with a brief summary of what you fixed."
)


class Agent:
    """Runs the LLM <-> Tool feedback loop under harness guardrails."""

    def __init__(self, config, client=None):
        self.config = config
        self.client = client or OpenAI(
            base_url=config.base_url,
            api_key=config.api_key,
        )
        self.policy = Policy(
            workspace=config.workspace,
            protect_tests=config.protect_tests,
        )
        self.toolkit = Toolkit(workspace=config.workspace)
        self.tracer = TraceLogger(
            trace_dir=config.trace_dir,
            run_label=config.run_label,
        )

    def _build_system_prompt(self):
        """Combine base instructions with AGENTS.md rules if enabled."""
        agents_md = self.config.load_agents_md()
        if not agents_md:
            return BASE_SYSTEM_PROMPT
        return f"{BASE_SYSTEM_PROMPT}\n\n# Project Rules (AGENTS.md)\n{agents_md}"

    def _call_llm(self, messages):
        """Call the OpenAI-compatible chat completions endpoint and measure latency."""
        start = time.time()
        response = self.client.chat.completions.create(
            model=self.config.model,
            messages=messages,
            tools=TOOL_SCHEMAS,
        )
        latency_ms = int((time.time() - start) * 1000)
        return response, latency_ms

    def _extract_tokens(self, response):
        """Safely read token counts from the API response."""
        usage = getattr(response, "usage", None)
        if not usage:
            return 0, 0, 0
        prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
        completion_tokens = getattr(usage, "completion_tokens", 0) or 0
        total_tokens = getattr(usage, "total_tokens", 0) or (
            prompt_tokens + completion_tokens
        )
        return prompt_tokens, completion_tokens, total_tokens

    def _assistant_message_to_dict(self, msg):
        """Convert an SDK message object into a plain dict for portability across providers."""
        entry = {
            "role": "assistant",
            "content": msg.content or "",
        }
        if msg.tool_calls:
            entry["tool_calls"] = []
            for call in msg.tool_calls:
                entry["tool_calls"].append(
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments,
                        },
                    }
                )
        return entry

    def run(self, task, verbose=True):
        """Run the agent on a task string and return a result summary dict."""
        run_start = time.time()
        messages = [
            {"role": "system", "content": self._build_system_prompt()},
            {"role": "user", "content": task},
        ]

        total_tokens = 0
        denied_calls = 0
        verify_attempts = 0
        steps_taken = 0
        last_signature = None
        consecutive_repeats = 0
        final_answer = "STOPPED: step budget exhausted"
        stopped_reason = "budget_exhausted"

        for step in range(1, self.config.max_steps + 1):
            steps_taken = step
            response, latency_ms = self._call_llm(messages)
            prompt_tok, comp_tok, step_tok = self._extract_tokens(response)
            total_tokens += step_tok

            msg = response.choices[0].message
            messages.append(self._assistant_message_to_dict(msg))

            # Case 1: Model answered without requesting any tool calls
            if not msg.tool_calls:
                answer = (msg.content or "").strip()
                self.tracer.log_event(step, "model_response", answer)

                if self.config.verify and verify_attempts < self.config.verify_retries:
                    verify_attempts += 1
                    passed, pytest_out = run_pytest(self.config.workspace)
                    short_out = truncate_text(pytest_out, self.config.max_tool_chars)
                    self.tracer.log_event(
                        step,
                        "verify",
                        {
                            "attempt": verify_attempts,
                            "passed": passed,
                            "output": short_out,
                        },
                    )

                    if verbose:
                        status = "PASS" if passed else "FAIL"
                        print(f"[step {step}] verify #{verify_attempts}: {status}")

                    if passed:
                        final_answer = answer or "All tests pass."
                        stopped_reason = "verified_pass"
                        break

                    # Feed failing test output back so the model can fix it
                    feedback = (
                        f"Verification failed (attempt {verify_attempts}/{self.config.verify_retries}). "
                        f"Tests still fail:\n{short_out}\n"
                        "Inspect the failure and fix the source code."
                    )
                    messages.append({"role": "user", "content": feedback})
                    continue

                final_answer = answer or "(empty response)"
                stopped_reason = "model_done"
                break

            # Case 2: Model requested one or more tool calls
            loop_stopped = False
            for call in msg.tool_calls:
                tool_name = call.function.name
                raw_args = call.function.arguments or "{}"

                try:
                    args = json.loads(raw_args)
                except json.JSONDecodeError as err:
                    args = {}
                    result = f"ERROR: Invalid JSON arguments for {tool_name}: {err}"
                    self.tracer.log_step(
                        step=step,
                        tool=tool_name,
                        args={"raw": raw_args},
                        result=result,
                        denied=False,
                        prompt_tokens=prompt_tok,
                        completion_tokens=comp_tok,
                        total_tokens=step_tok,
                        latency_ms=latency_ms,
                    )
                    messages.append(
                        {"role": "tool", "tool_call_id": call.id, "content": result}
                    )
                    continue

                # Loop detection: track consecutive identical (tool, args) calls
                signature = (tool_name, json.dumps(args, sort_keys=True))
                if signature == last_signature:
                    consecutive_repeats += 1
                else:
                    last_signature = signature
                    consecutive_repeats = 1
                repeat_count = consecutive_repeats

                if self.config.loop_limit and repeat_count > self.config.loop_limit:
                    warning = (
                        f"LOOP DETECTED: You repeated {tool_name} with the exact same "
                        f"arguments {repeat_count} times. Stopping run."
                    )
                    self.tracer.log_event(step, "loop_stopped", warning)
                    if verbose:
                        print(f"[step {step}] {warning}")
                    final_answer = f"STOPPED: {warning}"
                    stopped_reason = "loop_detected"
                    loop_stopped = True
                    break

                if self.config.loop_limit and repeat_count == self.config.loop_limit:
                    result = (
                        f"LOOP WARNING: You have called {tool_name} with the exact same "
                        f"arguments {repeat_count} times. Try a different approach."
                    )
                    self.tracer.log_event(step, "loop_warning", result)
                    if verbose:
                        print(f"[step {step}] {result}")
                    messages.append(
                        {"role": "tool", "tool_call_id": call.id, "content": result}
                    )
                    continue

                # Permission gate
                allowed, reason = self.policy.check(tool_name, args)
                if not allowed:
                    denied_calls += 1
                    result = f"DENIED: {reason}"
                else:
                    result = self.toolkit.execute(tool_name, args)

                # Truncate tool output to protect context window
                result = truncate_text(result, self.config.max_tool_chars)

                if verbose:
                    tag = "DENIED" if not allowed else "OK"
                    print(f"[step {step}] {tool_name}({args}) -> {tag}")

                self.tracer.log_step(
                    step=step,
                    tool=tool_name,
                    args=args,
                    result=result,
                    denied=not allowed,
                    prompt_tokens=prompt_tok,
                    completion_tokens=comp_tok,
                    total_tokens=step_tok,
                    latency_ms=latency_ms,
                )

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": result,
                    }
                )

            if loop_stopped:
                break

        duration_ms = int((time.time() - run_start) * 1000)
        summary = {
            "model": self.config.model,
            "base_url": self.config.base_url,
            "workspace": self.config.workspace,
            "steps": steps_taken,
            "total_tokens": total_tokens,
            "denied_calls": denied_calls,
            "verify_attempts": verify_attempts,
            "stopped_reason": stopped_reason,
            "duration_ms": duration_ms,
            "trace_file": self.tracer.file_path,
            "final_answer": final_answer,
        }
        self.tracer.log_summary(summary)
        return summary
