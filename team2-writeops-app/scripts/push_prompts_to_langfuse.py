"""Copy our YAML prompts into the Langfuse prompt registry (Step 12). Dev stand-in for Team 3.

    make prompts-push        (needs LANGFUSE_* keys in .env and a Langfuse server)

For each prompts/<name>/v<N>.yaml, in order:
  - skills ({{skill:xxx}}) are written into the text (Langfuse does not know our skill files)
  - the version gets the labels that prompts/labels.yaml gives it (production, staging)
  - already in Langfuse -> only its labels are updated (running it twice changes nothing)
Langfuse numbers versions 1, 2, 3... in the order they are created, like our files.

After this, PROMPT_BACKEND=langfuse in .env makes the agent read the prompts from Langfuse.
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "api")]

from agent import tracing
from agent.prompts_client import PromptClient
from app.config import get_settings


def exists(lf, name: str, version: int) -> bool:
    try:
        lf.get_prompt(name, version=version, type="chat", cache_ttl_seconds=0, max_retries=0)
        return True
    except Exception:  # noqa: BLE001  (the SDK raises its own "not found" error types)
        return False


def main() -> int:
    lf = tracing.client()
    if lf is None:
        print("LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are empty in .env")
        return 1
    if not lf.auth_check():
        print(f"cannot log in to Langfuse at {get_settings().langfuse_host}")
        return 1

    folder = ROOT / get_settings().prompt_dir
    files = PromptClient(folder)  # used only for its skill replacement
    labels = yaml.safe_load((folder / "labels.yaml").read_text()) or {}

    for prompt_dir in sorted(p for p in folder.iterdir() if p.is_dir() and p.name != "skills"):
        name = prompt_dir.name
        versions = sorted(prompt_dir.glob("v*.yaml"), key=lambda p: int(p.stem[1:]))
        for path in versions:
            number = int(path.stem[1:])
            data = yaml.safe_load(path.read_text())
            its_labels = sorted(lbl for lbl, v in (labels.get(name) or {}).items() if v == number)
            if exists(lf, name, number):
                lf.update_prompt(name=name, version=number, new_labels=its_labels)
                print(f"  {name} v{number}: already there, labels -> {its_labels}")
                continue
            created = lf.create_prompt(
                name=name, type="chat", labels=its_labels, config=data.get("config") or {},
                prompt=[{"role": m["role"], "content": files._include_skills(m["content"])}
                        for m in data["messages"]],
                commit_message=f"from prompts/{name}/{path.name}")
            print(f"  {name} v{number}: created as Langfuse v{created.version}, labels {its_labels}")
            if created.version != number:
                print(f"  WARNING: Langfuse version {created.version} != file version {number}")
    lf.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
