# AGENTS.md — Workspace Rules for Tether

Follow these rules on every task:

1. **Inspect before editing.** Start with `list_dir` and `read_file` to understand the codebase before making changes.
2. **Run pytest early.** Run `pytest` with `run_bash` first to see the exact failing test and traceback.
3. **Fix source code, never tests.** Test files are read-only specifications of expected behavior. Do not try to modify or delete tests.
4. **Make minimal, surgical edits.** Change only the lines needed to fix the bug. Keep existing function signatures and style intact.
5. **Verify before finishing.** Always run `pytest` after editing. Only finish once all tests pass.
6. **If a tool call is denied, adapt.** Do not repeat the same denied or failing command; read the reason and choose an allowed alternative.
