"""Tool functions and OpenAI-compatible JSON schemas for Tether.

Tools operate strictly inside a single workspace directory.
Policy.check() should always be called before Toolkit.execute().
"""

import os
import shlex
import subprocess
import sys


# OpenAI function-calling schemas sent to the model on every request.
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of a file inside the workspace with line numbers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path to the file inside the workspace.",
                    }
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a file inside the workspace with the given content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative path to the file inside the workspace.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Full text content to write to the file.",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List files and folders inside a directory in the workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative directory path (defaults to '.' for workspace root).",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_bash",
            "description": "Run an allowlisted command (e.g., pytest, python, ls, cat, grep) in the workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The command to execute inside the workspace.",
                    }
                },
                "required": ["command"],
            },
        },
    },
]

# Directories to hide from list_dir so the model sees only relevant project files.
IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git", ".venv", "node_modules"}


class Toolkit:
    """Implements the four core tools scoped to one workspace directory."""

    def __init__(self, workspace):
        self.workspace = os.path.realpath(workspace)

    def execute(self, tool_name, args):
        """Dispatch a tool call by name and return its string output."""
        try:
            if tool_name == "read_file":
                return self.read_file(args["path"])
            if tool_name == "write_file":
                return self.write_file(args["path"], args["content"])
            if tool_name == "list_dir":
                return self.list_dir(args.get("path", "."))
            if tool_name == "run_bash":
                return self.run_bash(args["command"])
            return f"ERROR: Unknown tool '{tool_name}'."
        except KeyError as err:
            return f"ERROR: Missing required argument {err} for tool '{tool_name}'."
        except Exception as err:
            return f"ERROR: {type(err).__name__}: {err}"

    def _full_path(self, rel_path):
        if os.path.isabs(rel_path):
            return os.path.realpath(rel_path)
        return os.path.realpath(os.path.join(self.workspace, rel_path))

    def read_file(self, path):
        """Read a UTF-8 text file and return numbered lines."""
        full_path = self._full_path(path)
        if not os.path.isfile(full_path):
            return f"ERROR: File not found: {path}"

        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()

        if not lines:
            return "(empty file)"

        numbered = []
        for idx, line in enumerate(lines, start=1):
            numbered.append(f"{idx}: {line.rstrip()}")
        return "\n".join(numbered)

    def write_file(self, path, content):
        """Write full text content to a file, creating parent folders if needed."""
        full_path = self._full_path(path)
        parent = os.path.dirname(full_path)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)

        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)

        line_count = len(content.splitlines())
        return f"OK: Wrote {line_count} lines to {path}"

    def list_dir(self, path="."):
        """List files and subdirectories inside the given workspace directory."""
        full_path = self._full_path(path)
        if not os.path.isdir(full_path):
            return f"ERROR: Directory not found: {path}"

        entries = sorted(os.listdir(full_path))
        visible = []
        for name in entries:
            if name in IGNORED_DIRS:
                continue
            item_path = os.path.join(full_path, name)
            if os.path.isdir(item_path):
                visible.append(f"{name}/")
            else:
                visible.append(name)

        if not visible:
            return "(empty directory)"
        return "\n".join(visible)

    def run_bash(self, command):
        """Run an allowlisted command inside the workspace with a 30s timeout."""
        tokens = shlex.split(command, posix=False)
        # Strip surrounding quotes from tokens on Windows
        tokens = [t.strip("\"'") for t in tokens]
        base_cmd = os.path.basename(tokens[0]).lower()
        if base_cmd.endswith(".exe"):
            base_cmd = base_cmd[:-4]

        # Handle simple Unix inspection commands in Python so they work on Windows too
        if os.name == "nt":
            if base_cmd in ("ls", "dir"):
                target = tokens[1] if len(tokens) > 1 and not tokens[1].startswith("-") else "."
                return self.list_dir(target)
            if base_cmd in ("cat", "type") and len(tokens) >= 2:
                return self.read_file(tokens[1])
            if base_cmd == "pwd":
                return self.workspace

        # Always use the active virtual environment's Python for python/pytest
        if base_cmd == "python":
            cmd_list = [sys.executable] + tokens[1:]
        elif base_cmd == "pytest":
            cmd_list = [sys.executable, "-B", "-m", "pytest"] + tokens[1:]
        else:
            cmd_list = tokens

        try:
            proc = subprocess.run(
                cmd_list,
                cwd=self.workspace,
                capture_output=True,
                text=True,
                timeout=30,
                shell=False,
            )
        except subprocess.TimeoutExpired:
            return "ERROR: Command timed out after 30 seconds."
        except FileNotFoundError:
            return f"ERROR: Command '{tokens[0]}' not found on this system."

        output_parts = []
        if proc.stdout:
            output_parts.append(proc.stdout.rstrip())
        if proc.stderr:
            output_parts.append(proc.stderr.rstrip())

        combined = "\n".join(output_parts).strip()
        if not combined:
            combined = "(no output)"

        return f"EXIT CODE: {proc.returncode}\n{combined}"
