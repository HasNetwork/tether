"""JSONL trace logger for Tether.

Every tool call, verification check, and run summary is appended to
traces/<run_id>.jsonl so you can inspect failures and measure cost/steps.
"""

import json
import os
from datetime import datetime, timezone


class TraceLogger:
    """Appends structured JSONL records for a single agent run."""

    def __init__(self, trace_dir="traces", run_label=""):
        self.trace_dir = trace_dir
        os.makedirs(self.trace_dir, exist_ok=True)

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        safe_label = "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in run_label
        ).strip("_")

        if safe_label:
            self.run_id = f"{stamp}_{safe_label}"
        else:
            self.run_id = stamp

        self.file_path = os.path.join(self.trace_dir, f"{self.run_id}.jsonl")

    def _write_record(self, record):
        record["timestamp"] = datetime.now(timezone.utc).isoformat()
        with open(self.file_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def log_step(
        self,
        step,
        tool,
        args,
        result,
        denied=False,
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
        latency_ms=0,
    ):
        """Log one tool call step."""
        self._write_record(
            {
                "type": "step",
                "step": step,
                "tool": tool,
                "args": args,
                "denied": denied,
                "result": result,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "latency_ms": latency_ms,
            }
        )

    def log_event(self, step, event, detail):
        """Log a harness event (e.g., verify check, loop warning, model answer)."""
        self._write_record(
            {
                "type": "event",
                "step": step,
                "event": event,
                "detail": detail,
            }
        )

    def log_summary(self, summary):
        """Log final run metrics at the end of the run."""
        record = {"type": "summary"}
        record.update(summary)
        self._write_record(record)
