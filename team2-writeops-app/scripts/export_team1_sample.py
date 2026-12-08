"""Make data/team1_sample/ with Team 1's OWN poller (Step 9), so our sample is in their exact format.

    make export-team1-sample          (needs internet: reads the public gov.uk news feed)

It runs ../team1-data-pipeline/ingest/poll.py in --dry-run (prints events, sends nothing to
Kafka, changes nothing in Team 1's folder), in a temporary environment with Team 1's own
dependencies (uv run --no-project --with ...), and keeps the JSON event lines.
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEAM1 = ROOT.parent / "team1-data-pipeline"
OUT = ROOT / "data" / "team1_sample" / "news_article_ingested.jsonl"
DEPS = ["httpx>=0.27,<1", "trafilatura>=1.8,<2", "confluent-kafka[avro]>=2.8,<3"]  # Team 1's


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", default="gov_uk", help="Team 1 feed adapter (news events)")
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    if not (TEAM1 / "ingest" / "poll.py").exists():
        sys.exit(f"Team 1's repo not found at {TEAM1}")

    code = ("import sys; sys.path.insert(0, '.'); from ingest.poll import main; "
            f"sys.exit(main(['--source', {args.source!r}, '--limit', '{args.limit}', '--dry-run']))")
    cmd = ["uv", "run", "--no-project", "--python", "3.11"]
    for dep in DEPS:
        cmd += ["--with", dep]
    out = subprocess.run([*cmd, "python", "-c", code], cwd=TEAM1, capture_output=True,
                         text=True, timeout=600, check=False)
    events = [line for line in out.stdout.splitlines() if line.startswith("{")]
    if out.returncode != 0 or not events:
        sys.exit(f"Team 1 poller failed ({out.returncode}): {out.stderr[-800:]}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(events) + "\n", encoding="utf-8")
    print(f"{len(events)} real Team 1 events -> {OUT.relative_to(ROOT)}")
    print([line for line in out.stdout.splitlines() if not line.startswith("{")][-1:])


if __name__ == "__main__":
    main()
