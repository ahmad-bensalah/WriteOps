"""Step 7 - prompts loaded by name + label from YAML files (Team 3 format)."""

import pytest

from agent.prompts_client import PromptClient, PromptNotFound
from app.config import PROJECT_ROOT

ALL = ["article-extract", "news-research", "article-writer", "fact-checker", "editorial-review"]


@pytest.mark.parametrize("name", ALL)
def test_every_prompt_has_a_production_version(name):
    p = PromptClient(PROJECT_ROOT / "prompts").get(name, label="production")
    assert p.name == name and p.version >= 1
    assert p.messages[0]["role"] == "system"


def test_compile_fills_variables_and_skills():
    p = PromptClient(PROJECT_ROOT / "prompts").get("article-writer")
    msgs = p.compile(facts="- 600 MW", context="(none)", guidelines="(none)", target_length=500,
                     editorial_issues="(none)")
    assert "Never round" in msgs[0]["content"]          # {{skill:numbers-accuracy}} included
    assert "- 600 MW" in msgs[1]["content"] and "500 words" in msgs[1]["content"]
    assert "{{" not in msgs[0]["content"] + msgs[1]["content"]
    assert p.ref == "article-writer:1"


def test_missing_variable_is_an_error():
    p = PromptClient(PROJECT_ROOT / "prompts").get("article-writer")
    with pytest.raises(ValueError, match="missing variables"):
        p.compile(facts="x")


def test_unknown_label_is_an_error():
    with pytest.raises(PromptNotFound):
        PromptClient(PROJECT_ROOT / "prompts").get("article-writer", label="canary-xyz")


def test_source_down_uses_the_last_cached_prompt(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "labels.yaml").write_text("p: {production: 1}\n")
    (tmp_path / "p" / "v1.yaml").write_text(
        "name: p\nvariables: [x]\nmessages:\n  - role: system\n    content: 'hi {{x}}'\n")
    client = PromptClient(tmp_path, ttl_seconds=0)        # ttl 0 = always reload
    assert client.get("p").version == 1
    (tmp_path / "labels.yaml").write_text(":: broken yaml ::[")   # the registry breaks
    assert client.get("p").compile(x="Sara")[0]["content"] == "hi Sara"
