"""Build regression cases from the AI application's database (writeops_app).

One case per published article: the press release (articles.source_text) is the input, the
published version (article_versions.kind = 'published') is the reference, and the target
length is the journalist's request. Articles with a numbers-related correction tag become
`targeted` cases for the numbers issue.

    make export-cases APP_DATABASE_URL=postgresql+psycopg://writeops:writeops@localhost:5432/writeops_app

The articles used to generate a candidate (issue examples) must not also be scored on it
(handbook §27, mistake 4): pass --exclude-feedback to drop them.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sqlalchemy import create_engine, text

from evaluation.dataset import Case, write_jsonl

QUERY = text(
    """
    SELECT a.article_id, a.source_text, a.target_length_words, a.section,
           pub.body AS published,
           COALESCE(
             (SELECT json_agg(t) FROM feedback f, jsonb_array_elements_text(f.correction_tags) t
              WHERE f.article_id = a.article_id), '[]'::json) AS tags
    FROM articles a
    JOIN LATERAL (
      SELECT body FROM article_versions v
      WHERE v.article_id = a.article_id AND v.kind = 'published'
      ORDER BY v.created_at DESC LIMIT 1
    ) pub ON TRUE
    WHERE a.status = 'PUBLISHED'
    ORDER BY a.created_at
    """
)


def build_cases(rows, excluded_articles: set[str], target_label: str) -> list[Case]:  # noqa: ANN001
    cases = []
    for r in rows:
        if r.article_id in excluded_articles:
            continue
        tags = r.tags if isinstance(r.tags, list) else json.loads(r.tags or "[]")
        cases.append(
            Case(
                case_id=f"app-{r.article_id}",
                source_text=r.source_text,
                kind="targeted" if target_label in tags else "regression",
                target_length=r.target_length_words,
                reference=r.published,
                topic=r.section,
                issue_label=target_label if target_label in tags else None,
            )
        )
    return cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--out", type=Path, default=Path("evaluation/datasets/app_cases.jsonl"))
    parser.add_argument("--target-label", default="factual_error")
    parser.add_argument(
        "--exclude-articles",
        type=Path,
        help="file with one article_id per line (articles used as generator examples)",
    )
    args = parser.parse_args()
    excluded = set()
    if args.exclude_articles:
        excluded = {x.strip() for x in args.exclude_articles.read_text().split() if x.strip()}
    with create_engine(args.database_url).connect() as conn:
        rows = conn.execute(QUERY).all()
    cases = build_cases(rows, excluded, args.target_label)
    write_jsonl(args.out, cases)
    kinds = {k: sum(c.kind == k for c in cases) for k in ("regression", "targeted")}
    print(f"export-cases: {len(cases)} cases {kinds} -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
