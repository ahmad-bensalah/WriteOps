"""Improvement CLI.

  python -m improvement.cli generate --issue C-factual_error-ab12cd [--prompt article-writer]

Writes candidates/<candidate_id>.yaml and candidates/<candidate_id>.exclude (the article ids
used as examples, for `make export-cases EXCLUDE=...`), and registers the candidate in the
registry as created by `llmops-improvement-engine`. The registry lints it straight away.
"""

from __future__ import annotations

import argparse

from sqlalchemy import func, select

from improvement import generate
from registry import service
from registry.db import Correction, PromptCandidate, RecurringIssue, make_sessionmaker
from registry.labels import FileLabelStore
from shared.config import ROOT, get_settings
from shared.llm import get_llm

ENGINE = "llmops-improvement-engine"


def _generate(args: argparse.Namespace) -> int:
    settings = get_settings()
    store = FileLabelStore(settings.prompts_dir)
    sessions = make_sessionmaker(settings.database_url)
    with sessions() as db:
        row = db.get(RecurringIssue, args.issue)
        if row is None:
            print(f"issue {args.issue} not found: run `make detect` first")
            return 2
        taken = db.scalar(
            select(func.count())
            .select_from(PromptCandidate)
            .where(PromptCandidate.issue_id == args.issue)
        )
        if taken >= generate.MAX_CANDIDATES_PER_ISSUE:
            print(
                f"issue {args.issue} already has {taken} candidates (max "
                f"{generate.MAX_CANDIDATES_PER_ISSUE})"
            )
            return 1
        issue = {
            "label": row.label,
            "size": row.size,
            "distinct_articles": row.distinct_articles,
            "examples": row.examples,
            "numbers_share": sum(e.get("numbers_changed", False) for e in row.examples)
            / max(1, len(row.examples)),
        }
        version = store.current(args.prompt, "production")
        baseline = store.read(args.prompt, version)
        proposal = generate.propose(get_llm(settings), baseline, issue)
        note = f"{args.issue}: {proposal['rationale']}"[:300]
        content = generate.apply_instruction(baseline, proposal["instruction"], note)
        cand = service.create_candidate(
            db,
            store,
            name=args.prompt,
            content=content,
            created_by=ENGINE,
            issue_id=args.issue,
            change_note=note,
        )
        used = db.scalars(
            select(Correction.article_id).where(Correction.feedback_id.in_(row.feedback_ids))
        ).all()

    out = ROOT / "candidates"
    out.mkdir(exist_ok=True)
    (out / f"{cand.candidate_id}.yaml").write_text(generate.to_yaml(content))
    (out / f"{cand.candidate_id}.exclude").write_text(
        "\n".join(sorted({a for a in used if a})) + "\n"
    )
    print(f"candidate {cand.candidate_id} v{cand.version} status={cand.status}")
    print(f"  instruction: {proposal['instruction']}")
    print(f"  rationale:   {proposal['rationale']}")
    print(f"  risk:        {proposal['risk']}")
    if cand.lint_problems:
        print(f"  lint: {cand.lint_problems}")
    print(f"  files: candidates/{cand.candidate_id}.yaml, .exclude")
    return 0 if cand.status == "VALIDATED" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="improvement.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--issue", required=True)
    g.add_argument("--prompt", default="article-writer")
    g.set_defaults(func=_generate)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
