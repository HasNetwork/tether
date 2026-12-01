"""Permission gate for Tether.

Every tool call passes through Policy.check() before execution.
If a call is blocked, the harness returns "DENIED: <reason>" to the model
instead of crashing so the model can adjust its plan.
"""

import os
import shlex


# Commands the agent is allowed to run via run_bash.
ALLOWED_COMMANDS = {
    "python",
    "pytest",
    "ls",
    "dir",
    "cat",
    "type",
    "grep",
    "findstr",
    "head",
    "tail",
    "wc",
    "echo",
    "pwd",
}

# Shell operators and dangerous commands that are always blocked.
BLOCKED_PATTERNS = [
    "&&",
    "||",
    ";",
    "|",
    "`",
    "$(",
    ">",
    "<",
    "rm ",
    "rm\t",
    "del ",
    "rmdir",
    "curl",
    "wget",
    "sudo",
    "chmod",
    "chown",
    "powershell",
    "cmd ",
    "bash ",
    "sh ",
]


class Policy:
    """Checks whether a requested tool call is safe to execute."""

    def __init__(self, workspace, protect_tests=True):
        self.workspace = os.path.realpath(workspace)
        self.protect_tests = protect_tests

    def check(self, tool_name, args):
        """Return (allowed: bool, reason: str) for a tool call."""
        if not isinstance(args, dict):
            return False, "Tool arguments must be a JSON object."

        if tool_name in ("read_file", "list_dir"):
            path = args.get("path", "." if tool_name == "list_dir" else "")
            return self._check_path(path)

        if tool_name == "write_file":
            path = args.get("path", "")
            ok, reason = self._check_path(path)
            if not ok:
                return False, reason
            if self.protect_tests and self._is_test_file(path):
                return False, "Test files are read-only. Fix the source code, not the tests."
            return True, "allowed"

        if tool_name == "run_bash":
            command = args.get("command", "")
            return self._check_command(command)

        return False, f"Unknown tool '{tool_name}'."

    def _check_path(self, rel_path):
        """Ensure a file or directory path stays inside the workspace."""
        if not isinstance(rel_path, str) or not rel_path.strip():
            return False, "Path cannot be empty."

        # Reject obvious parent-directory traversal
        normalized = rel_path.replace("\\", "/")
        parts = normalized.split("/")
        if ".." in parts:
            return False, f"Path traversal ('..') is not allowed: {rel_path}"

        # Reject absolute paths pointing outside the workspace
        if os.path.isabs(rel_path):
            target = os.path.realpath(rel_path)
        else:
            target = os.path.realpath(os.path.join(self.workspace, rel_path))

        # Check containment using commonpath
        try:
            common = os.path.commonpath([self.workspace, target])
        except ValueError:
            return False, f"Path is outside workspace: {rel_path}"

        if common != self.workspace:
            return False, f"Path is outside workspace: {rel_path}"

        return True, "allowed"

    def _is_test_file(self, rel_path):
        """Return True if the path looks like a pytest test file."""
        normalized = rel_path.replace("\\", "/").lower()
        filename = os.path.basename(normalized)
        parts = normalized.split("/")

        if filename.startswith("test_") and filename.endswith(".py"):
            return True
        if filename.endswith("_test.py"):
            return True
        if "tests" in parts and filename.endswith(".py"):
            return True
        return False

    def _check_command(self, command):
        """Ensure run_bash only executes allowlisted, safe commands."""
        if not isinstance(command, str) or not command.strip():
            return False, "Command cannot be empty."

        lowered = command.strip().lower()

        # Block dangerous shell operators and commands
        for pattern in BLOCKED_PATTERNS:
            if pattern in lowered:
                return False, f"Command contains blocked pattern '{pattern.strip()}'."

        # Split command into tokens
        try:
            tokens = shlex.split(command, posix=False)
        except ValueError as err:
            return False, f"Could not parse command: {err}"

        if not tokens:
            return False, "Command cannot be empty."

        # Check base command against allowlist
        base_cmd = os.path.basename(tokens[0]).lower()
        if base_cmd.endswith(".exe"):
            base_cmd = base_cmd[:-4]

        if base_cmd not in ALLOWED_COMMANDS:
            allowed_list = ", ".join(sorted(ALLOWED_COMMANDS))
            return False, f"Command '{base_cmd}' is not allowlisted. Allowed: {allowed_list}"

        # Block path traversal or outside-workspace paths in arguments
        for arg in tokens[1:]:
            clean_arg = arg.strip("\"'")
            if ".." in clean_arg.replace("\\", "/").split("/"):
                return False, f"Path traversal ('..') is not allowed in command argument: {arg}"
            if os.path.isabs(clean_arg):
                target = os.path.realpath(clean_arg)
                try:
                    common = os.path.commonpath([self.workspace, target])
                except ValueError:
                    return False, f"Absolute path outside workspace is not allowed: {arg}"
                if common != self.workspace:
                    return False, f"Absolute path outside workspace is not allowed: {arg}"

        return True, "allowed"
