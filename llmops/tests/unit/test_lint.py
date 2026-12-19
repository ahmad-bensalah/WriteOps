import copy

from registry.lint import lint


def problems(store, content, baseline=None):
    return lint(
        content,
        baseline,
        name="article-writer",
        skill_exists=lambda s: (store.dir / "skills" / f"{s}.yaml").exists(),
    )


def test_current_production_prompt_is_clean(store):
    base = store.read("article-writer", store.current("article-writer", "production"))
    assert problems(store, base, base) == []


def test_added_instruction_is_clean(store):
    base = store.read("article-writer", 1)
    cand = copy.deepcopy(base)
    cand["messages"][0]["content"] += "Check every number twice against the FACTS.\n"
    assert problems(store, cand, base) == []


def test_new_variable_is_rejected(store):
    base = store.read("article-writer", 1)
    cand = copy.deepcopy(base)
    cand["messages"][0]["content"] += "Audience: {{audience}}\n"
    found = problems(store, cand, base)
    assert any("undeclared variables" in p for p in found)


def test_removing_the_injection_guard_is_rejected(store):
    base = store.read("article-writer", 1)
    cand = copy.deepcopy(base)
    cand["messages"][0]["content"] = cand["messages"][0]["content"].replace(
        "{{skill:prompt-injection-guard}}", ""
    )
    cand["includes"] = [i for i in cand["includes"] if i != "skill:prompt-injection-guard"]
    assert "prompt-injection guard removed" in problems(store, cand, base)


def test_secret_like_text_is_rejected(store):
    base = store.read("article-writer", 1)
    cand = copy.deepcopy(base)
    cand["messages"][0]["content"] += "key gsk_abcdefghijklmnopqrstuvwx\n"
    assert "secret-like string in prompt text" in problems(store, cand, base)


def test_missing_skill_is_rejected(store):
    base = store.read("article-writer", 1)
    cand = copy.deepcopy(base)
    cand["messages"][0]["content"] += "{{skill:does-not-exist}}\n"
    cand["includes"].append("skill:does-not-exist")
    assert "skill file missing: skill:does-not-exist" in problems(store, cand, base)
