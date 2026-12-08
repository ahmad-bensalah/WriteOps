"""fact_checks.verdict accepts 'unverified' (Step 8)

The agent marks a claim "unverified" when the RAG (Qdrant) was down: we could not check it,
which is different from "unsupported" (we checked and found no evidence). Handbook T2-AC5.

Revision ID: d2b4e6f8a0c1
Revises: c1a3fef1dda9
Create Date: 2026-12-06
"""
from collections.abc import Sequence

from alembic import op

revision: str = "d2b4e6f8a0c1"
down_revision: str | None = "c1a3fef1dda9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW = "verdict IN ('supported', 'unsupported', 'contradicted', 'unverified')"
OLD = "verdict IN ('supported', 'unsupported', 'contradicted')"


def upgrade() -> None:
    op.drop_constraint("ck_fact_checks_verdict", "fact_checks", type_="check")
    op.create_check_constraint("ck_fact_checks_verdict", "fact_checks", NEW)


def downgrade() -> None:
    op.execute("UPDATE fact_checks SET verdict = 'unsupported' WHERE verdict = 'unverified'")
    op.drop_constraint("ck_fact_checks_verdict", "fact_checks", type_="check")
    op.create_check_constraint("ck_fact_checks_verdict", "fact_checks", OLD)
