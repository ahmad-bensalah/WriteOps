"""Where prompt versions and labels live. One source of truth: the AI application's prompts.

    ai-application/prompts/labels.yaml           label -> version per prompt
    ai-application/prompts/<name>/vN.yaml         one file per version (name, config, variables,
                                                  includes, messages, change_note)
    ai-application/prompts/skills/<skill>.yaml    reusable text, {{skill:<skill>}}

FileLabelStore   edits those files. The app reads them with PROMPT_BACKEND=file.
LangfuseLabelStore  writes the same files (Git stays the source of truth) AND moves the label
                 in Langfuse prompt management. The app reads Langfuse with PROMPT_BACKEND=langfuse.

The app caches a prompt for 60 s (PROMPT_CACHE_TTL_SECONDS), so a label move reaches the next
agent run within a minute: that cache is what makes rollback < 60 s possible (LLMOPS-AC6).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

import yaml

VAR = re.compile(r"\{\{\s*([a-zA-Z0-9_:\-]+)\s*\}\}")
LABELS = ("staging", "production-canary", "production")
_HEADER = (
    "# Which version of each prompt each label points to.\n"
    "# Managed by the LLMOps prompt registry (llmops/registry): promote and roll back through\n"
    "# its API, not by hand, so every move has an approval and an audit row.\n"
)


class LabelStore(Protocol):
    def current(self, name: str, label: str) -> int | None: ...

    def versions(self, name: str) -> list[int]: ...

    def read(self, name: str, version: int) -> dict: ...

    def write(self, name: str, version: int, content: dict) -> None: ...

    def move(self, name: str, label: str, version: int) -> int | None: ...


class FileLabelStore:
    def __init__(self, prompts_dir: Path) -> None:
        self.dir = prompts_dir

    @property
    def labels_file(self) -> Path:
        return self.dir / "labels.yaml"

    def _labels(self) -> dict:
        if not self.labels_file.exists():
            return {}
        return yaml.safe_load(self.labels_file.read_text()) or {}

    def current(self, name: str, label: str) -> int | None:
        version = (self._labels().get(name) or {}).get(label)
        return int(version) if version is not None else None

    def versions(self, name: str) -> list[int]:
        folder = self.dir / name
        if not folder.is_dir():
            return []
        return sorted(int(p.stem[1:]) for p in folder.glob("v*.yaml") if p.stem[1:].isdigit())

    def read(self, name: str, version: int) -> dict:
        path = self.dir / name / f"v{version}.yaml"
        if not path.exists():
            raise FileNotFoundError(path)
        return yaml.safe_load(path.read_text())

    def write(self, name: str, version: int, content: dict) -> None:
        path = self.dir / name / f"v{version}.yaml"
        if path.exists():
            raise FileExistsError(f"{path} exists: versions are immutable")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(content, sort_keys=False, allow_unicode=True, width=100))

    def move(self, name: str, label: str, version: int) -> int | None:
        if label not in LABELS:
            raise ValueError(f"unknown label {label!r}")
        if not (self.dir / name / f"v{version}.yaml").exists():
            raise FileNotFoundError(f"{name} v{version} has no file")
        labels = self._labels()
        previous = (labels.get(name) or {}).get(label)
        labels.setdefault(name, {})[label] = version
        lines = [_HEADER]
        for prompt, by_label in labels.items():
            pairs = ", ".join(f"{k}: {v}" for k, v in by_label.items())
            lines.append(f"{prompt}: {{{pairs}}}\n")
        self.labels_file.write_text("".join(lines))
        return int(previous) if previous is not None else None

    def skill_text(self, skill: str) -> str:
        data = yaml.safe_load((self.dir / "skills" / f"{skill}.yaml").read_text())
        return data["content"].strip()

    def inline_skills(self, text: str) -> str:
        def repl(m: re.Match) -> str:
            ref = m.group(1)
            return self.skill_text(ref[6:]) if ref.startswith("skill:") else m.group(0)

        return VAR.sub(repl, text)


class LangfuseLabelStore(FileLabelStore):
    """Files stay the source of truth; Langfuse gets the same versions and the label moves."""

    def __init__(self, prompts_dir: Path, langfuse) -> None:  # noqa: ANN001
        super().__init__(prompts_dir)
        self.lf = langfuse

    def current(self, name: str, label: str) -> int | None:
        try:
            return self.lf.get_prompt(name, label=label, type="chat", cache_ttl_seconds=0).version
        except Exception:  # noqa: BLE001  (SDK raises its own not-found types)
            return None

    def write(self, name: str, version: int, content: dict) -> None:
        super().write(name, version, content)
        created = self.lf.create_prompt(
            name=name,
            type="chat",
            labels=[],
            config=content.get("config") or {},
            prompt=[
                {"role": m["role"], "content": self.inline_skills(m["content"])}
                for m in content["messages"]
            ],
            commit_message=content.get("change_note") or f"llmops registry v{version}",
        )
        if created.version != version:
            raise RuntimeError(
                f"Langfuse created {name} v{created.version}, file is v{version}: "
                "run `make prompts-push` in ai-application/ to resync before promoting"
            )

    def move(self, name: str, label: str, version: int) -> int | None:
        previous = self.current(name, label)
        super().move(name, label, version)
        self.lf.update_prompt(name=name, version=version, new_labels=[label])
        return previous
