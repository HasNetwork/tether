"""Configuration for Tether.

Loads model provider settings from .env and exposes simple toggles
for every harness feature (budgets, truncation, verification, AGENTS.md, etc.).
"""

import os
from dotenv import load_dotenv


# Preset endpoints so you can swap between local Ollama and cloud providers easily.
PROVIDERS = {
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "api_key": "ollama",
        "model": "gemma4:12b",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "api_key_env": "GEMINI_API_KEY",
        "model": "gemini-2.5-flash",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "api_key_env": "GROQ_API_KEY",
        "model": "llama-3.3-70b-versatile",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "api_key_env": "OPENAI_API_KEY",
        "model": "gpt-4o-mini",
    },
}


class Config:
    """Holds all settings for a single Tether agent run."""

    def __init__(
        self,
        workspace=".",
        provider=None,
        base_url=None,
        api_key=None,
        model=None,
        max_steps=None,
        max_tool_chars=None,
        verify=True,
        verify_retries=None,
        use_agents_md=True,
        agents_md_path=None,
        protect_tests=True,
        loop_limit=3,
        trace_dir="traces",
        run_label="",
    ):
        load_dotenv()

        # Start from .env defaults (or Ollama if .env is not set)
        default_base_url = os.getenv("LLM_BASE_URL", PROVIDERS["ollama"]["base_url"])
        default_api_key = os.getenv("LLM_API_KEY", PROVIDERS["ollama"]["api_key"])
        default_model = os.getenv("LLM_MODEL", PROVIDERS["ollama"]["model"])

        # If a named provider preset is passed, use its defaults
        if provider:
            preset = PROVIDERS.get(provider.lower())
            if not preset:
                valid = ", ".join(PROVIDERS.keys())
                raise ValueError(f"Unknown provider '{provider}'. Choose from: {valid}")
            default_base_url = preset["base_url"]
            default_model = preset["model"]
            if "api_key_env" in preset:
                default_api_key = os.getenv(preset["api_key_env"], default_api_key)
            else:
                default_api_key = preset["api_key"]

        # Explicit arguments always win over presets and .env
        self.base_url = base_url or default_base_url
        self.api_key = api_key or default_api_key
        self.model = model or default_model

        self.workspace = os.path.abspath(workspace)

        # Budgets and safety settings
        self.max_steps = (
            max_steps if max_steps is not None else int(os.getenv("MAX_STEPS", "20"))
        )
        self.max_tool_chars = (
            max_tool_chars
            if max_tool_chars is not None
            else int(os.getenv("MAX_TOOL_CHARS", "4000"))
        )
        self.verify = verify
        self.verify_retries = (
            verify_retries
            if verify_retries is not None
            else int(os.getenv("VERIFY_RETRIES", "3"))
        )
        self.use_agents_md = use_agents_md
        self.agents_md_path = agents_md_path
        self.protect_tests = protect_tests
        self.loop_limit = loop_limit
        self.trace_dir = trace_dir
        self.run_label = run_label

    def load_agents_md(self):
        """Load project rules from AGENTS.md if enabled and present."""
        if not self.use_agents_md:
            return ""

        # Check explicit path, then workspace/AGENTS.md, then repo root AGENTS.md
        candidates = []
        if self.agents_md_path:
            candidates.append(self.agents_md_path)
        candidates.append(os.path.join(self.workspace, "AGENTS.md"))
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        candidates.append(os.path.join(repo_root, "AGENTS.md"))

        for path in candidates:
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8") as f:
                    return f.read().strip()
        return ""
