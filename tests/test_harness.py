"""Unit tests for the Tether harness.

These tests verify the guardrails, tools, truncation, tracing, loop detection,
and verification feedback loop without needing a live LLM.
"""

import json
import os
from types import SimpleNamespace

from tether.agent import Agent
from tether.config import Config
from tether.context import truncate_text
from tether.policy import Policy
from tether.tools import Toolkit
from tether.trace import TraceLogger


# --- Policy tests ---

def test_policy_allows_safe_paths_and_blocks_traversal(tmp_path):
    policy = Policy(str(tmp_path))

    ok, _ = policy.check("read_file", {"path": "src/app.py"})
    assert ok is True

    ok, reason = policy.check("read_file", {"path": "../secret.txt"})
    assert ok is False
    assert ".." in reason

    ok, reason = policy.check("write_file", {"path": "/etc/passwd", "content": "x"})
    assert ok is False
    assert "outside workspace" in reason.lower()


def test_policy_protects_test_files_by_default(tmp_path):
    policy = Policy(str(tmp_path), protect_tests=True)

    ok, reason = policy.check("write_file", {"path": "tests/test_math.py", "content": ""})
    assert ok is False
    assert "read-only" in reason.lower()

    ok, _ = policy.check("write_file", {"path": "src/math_utils.py", "content": "x = 1\n"})
    assert ok is True


def test_policy_command_allowlist_and_blocklist(tmp_path):
    policy = Policy(str(tmp_path))

    assert policy.check("run_bash", {"command": "pytest -q"})[0] is True
    assert policy.check("run_bash", {"command": "python app.py"})[0] is True
    assert policy.check("run_bash", {"command": "rm -rf /"})[0] is False
    assert policy.check("run_bash", {"command": "curl https://example.com"})[0] is False
    assert policy.check("run_bash", {"command": "sudo ls"})[0] is False
    assert policy.check("run_bash", {"command": "ls && rm -rf ."})[0] is False
    assert policy.check("run_bash", {"command": "cat ../secret.txt"})[0] is False


# --- Context truncation tests ---

def test_truncate_text_keeps_tail_with_notice():
    text = "A" * 500 + "IMPORTANT_ERROR"
    out = truncate_text(text, 50)
    assert out.startswith("[TRUNCATED:")
    assert out.endswith("IMPORTANT_ERROR")
    assert len(out) < len(text)


def test_truncate_text_disabled_when_zero():
    text = "A" * 5000
    assert truncate_text(text, 0) == text


# --- Toolkit tests ---

def test_toolkit_read_write_list_and_run(tmp_path):
    tk = Toolkit(str(tmp_path))

    msg = tk.execute("write_file", {"path": "hello.py", "content": "print('hi')\n"})
    assert msg.startswith("OK:")

    content = tk.execute("read_file", {"path": "hello.py"})
    assert "1: print('hi')" in content

    listing = tk.execute("list_dir", {"path": "."})
    assert "hello.py" in listing

    run_out = tk.execute("run_bash", {"command": "python hello.py"})
    assert "EXIT CODE: 0" in run_out
    assert "hi" in run_out


# --- TraceLogger tests ---

def test_trace_logger_writes_valid_jsonl(tmp_path):
    tracer = TraceLogger(trace_dir=str(tmp_path), run_label="unit")
    tracer.log_step(
        step=1,
        tool="read_file",
        args={"path": "a.py"},
        result="1: x = 1",
        denied=False,
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
        latency_ms=42,
    )
    tracer.log_summary({"steps": 1, "total_tokens": 15})

    with open(tracer.file_path, "r", encoding="utf-8") as f:
        lines = [json.loads(line) for line in f]

    assert len(lines) == 2
    assert lines[0]["type"] == "step"
    assert lines[0]["tool"] == "read_file"
    assert lines[1]["type"] == "summary"


# --- Agent loop tests with a fake LLM client ---

class FakeClient:
    """Minimal stand-in for openai.OpenAI so we can test Agent.run() deterministically."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    def _create(self, model, messages, tools):
        return self._responses.pop(0)


def _make_response(content="", tool_calls=None, tokens=20):
    msg = SimpleNamespace(content=content, tool_calls=tool_calls)
    choice = SimpleNamespace(message=msg)
    usage = SimpleNamespace(
        prompt_tokens=tokens // 2,
        completion_tokens=tokens // 2,
        total_tokens=tokens,
    )
    return SimpleNamespace(choices=[choice], usage=usage)


def _make_tool_call(call_id, name, args_dict):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(args_dict)),
    )


def test_agent_verification_loop_recovers_from_premature_done(tmp_path):
    # Create a tiny buggy workspace
    (tmp_path / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (tmp_path / "test_app.py").write_text(
        "from app import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )

    # Turn 1: model prematurely claims "done" -> harness runs pytest, sees failure, feeds it back
    # Turn 2: model fixes app.py
    # Turn 3: model says "done" -> harness runs pytest, passes!
    fake = FakeClient(
        [
            _make_response(content="I think it is done."),
            _make_response(
                tool_calls=[
                    _make_tool_call(
                        "call_1",
                        "write_file",
                        {"path": "app.py", "content": "def add(a, b):\n    return a + b\n"},
                    )
                ]
            ),
            _make_response(content="Fixed add() to use + instead of -."),
        ]
    )

    cfg = Config(
        workspace=str(tmp_path),
        verify=True,
        verify_retries=3,
        trace_dir=str(tmp_path / "traces"),
        run_label="verify_test",
    )
    agent = Agent(cfg, client=fake)
    result = agent.run("Fix the failing test", verbose=False)

    assert result["stopped_reason"] == "verified_pass"
    assert result["verify_attempts"] == 2
    assert os.path.isfile(result["trace_file"])


def test_agent_loop_detection_stops_repeated_calls(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")

    same_call = _make_tool_call("c1", "read_file", {"path": "a.py"})
    fake = FakeClient(
        [
            _make_response(tool_calls=[same_call]),
            _make_response(tool_calls=[same_call]),
            _make_response(tool_calls=[same_call]),  # loop warning at 3
            _make_response(tool_calls=[same_call]),  # loop stopped at 4
        ]
    )

    cfg = Config(
        workspace=str(tmp_path),
        verify=False,
        loop_limit=3,
        trace_dir=str(tmp_path / "traces"),
        run_label="loop_test",
    )
    agent = Agent(cfg, client=fake)
    result = agent.run("Read a.py", verbose=False)

    assert result["stopped_reason"] == "loop_detected"
