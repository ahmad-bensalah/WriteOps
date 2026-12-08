"""Prompts are loaded by NAME + LABEL, never written in the agent code (handbook §12.3, Team 3 §10).

    prompts = get_prompt_client()
    p = prompts.get("article-writer", label="production")
    messages = p.compile(facts="...", context="...", target_length=600, editorial_issues="")
    p.version  -> 1        (saved in the state: Team 3 compares prompt versions)
    p.config   -> {"temperature": 0.4, "max_tokens": 2000}

Backend "file" (now): Team 3's YAML format, one file per version:
    prompts/labels.yaml                  which version each label points to
    prompts/article-writer/v1.yaml       name, config, variables, includes, messages
    prompts/skills/numbers-accuracy.yaml reusable text, inserted with {{skill:numbers-accuracy}}
Backend "langfuse" (Step 12): same interface, prompts come from Team 3's registry (Langfuse
prompt management). Push our YAML files there with `make prompts-push` (dev stand-in for Team 3).
Switch with one setting: PROMPT_BACKEND=file | langfuse.

Cache: a prompt is kept 60 s. If the source is down, the last loaded prompt is used
(handbook §13.3: "use last cached production prompt, never a hardcoded one").
"""

import logging
import re
import time
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from agent import tracing
from app.config import PROJECT_ROOT, get_settings

log = logging.getLogger("agent.prompts")
VAR = re.compile(r"\{\{\s*([a-zA-Z0-9_:\-]+)\s*\}\}")


class PromptNotFound(Exception):
    pass


@dataclass
class Prompt:
    name: str
    version: int
    label: str
    messages: list[dict]                 # [{"role": "system", "content": "... {{facts}} ..."}]
    config: dict = field(default_factory=dict)
    variables: list[str] = field(default_factory=list)
    source: Any = None  # the Langfuse prompt object (langfuse backend): links traces to this version

    def compile(self, **values) -> list[dict]:
        """Fill {{variables}}. A missing variable is an error (a silent empty prompt is worse)."""
        missing = [v for v in self.variables if v not in values]
        if missing:
            raise ValueError(f"prompt {self.name} v{self.version}: missing variables {missing}")

        def fill(text: str) -> str:
            return VAR.sub(lambda m: str(values.get(m.group(1), m.group(0))), text)

        return [{"role": m["role"], "content": fill(m["content"])} for m in self.messages]

    @property
    def ref(self) -> str:
        """Short id for logs and the executions table, e.g. 'article-writer:1'."""
        return f"{self.name}:{self.version}"


class PromptClient:
    def __init__(self, prompt_dir: Path, ttl_seconds: int = 60):
        self.dir = prompt_dir
        self.ttl = ttl_seconds
        self._cache: dict[tuple[str, str], tuple[float, Prompt]] = {}

    def get(self, name: str, label: str = "production") -> Prompt:
        prompt = self._get(name, label)
        tracing.use_prompt(prompt)  # Step 12: the node's LLM calls are traced with this version
        return prompt

    def _get(self, name: str, label: str) -> Prompt:
        key = (name, label)
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < self.ttl:
            return cached[1]
        try:
            prompt = self._load(name, label)
        except Exception as e:
            if cached:  # source down or broken: keep using the last good prompt
                log.warning("prompt source failed, using cached prompt",
                            extra={"prompt": name, "label": label, "error": str(e)})
                return cached[1]
            raise
        self._cache[key] = (time.monotonic(), prompt)
        return prompt

    # --- file backend ---
    def _load(self, name: str, label: str) -> Prompt:
        labels = yaml.safe_load((self.dir / "labels.yaml").read_text()) or {}
        version = (labels.get(name) or {}).get(label)
        if version is None:
            raise PromptNotFound(f"no version of prompt {name!r} has label {label!r}")
        path = self.dir / name / f"v{version}.yaml"
        if not path.exists():
            raise PromptNotFound(f"{path} not found")
        data = yaml.safe_load(path.read_text())
        messages = [{"role": m["role"], "content": self._include_skills(m["content"])}
                    for m in data["messages"]]
        return Prompt(name=data["name"], version=int(version), label=label, messages=messages,
                      config=data.get("config") or {}, variables=data.get("variables") or [])

    def _include_skills(self, text: str) -> str:
        """Replace {{skill:xxx}} with the text of prompts/skills/xxx.yaml."""

        def skill(m: re.Match) -> str:
            ref = m.group(1)
            if not ref.startswith("skill:"):
                return m.group(0)  # a normal variable: filled later by compile()
            data = yaml.safe_load((self.dir / "skills" / f"{ref[6:]}.yaml").read_text())
            return data["content"].strip()

        return VAR.sub(skill, text)


class LangfusePromptClient(PromptClient):
    """Same interface, prompts from the Langfuse registry (Team 3). Same 60 s cache + fallback
    to the last good prompt (inherited get()). Skills are already inside the pushed text."""

    def _load(self, name: str, label: str) -> Prompt:
        lf = tracing.client()
        if lf is None:
            raise PromptNotFound("PROMPT_BACKEND=langfuse needs LANGFUSE_PUBLIC_KEY / SECRET_KEY")
        # cache_ttl_seconds=0: our own cache above decides (one cache, one rule)
        p = lf.get_prompt(name, label=label, type="chat", cache_ttl_seconds=0)
        return Prompt(name=name, version=p.version, label=label,
                      messages=[{"role": m["role"], "content": m["content"]}
                                for m in p.prompt if m.get("type", "message") == "message"],
                      config=dict(p.config or {}), variables=list(p.variables), source=p)


@cache
def get_prompt_client() -> PromptClient:
    settings = get_settings()
    cls = {"file": PromptClient, "langfuse": LangfusePromptClient}.get(settings.prompt_backend)
    if cls is None:
        raise ValueError(f"PROMPT_BACKEND={settings.prompt_backend!r}: use 'file' or 'langfuse'")
    return cls(PROJECT_ROOT / settings.prompt_dir, settings.prompt_cache_ttl_seconds)
