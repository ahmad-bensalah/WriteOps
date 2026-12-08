"""articles.review_note: the editor's last review comment (Step 11.5)

"Request changes" needs a reason the journalist can read on the article page. Before, the comment
only went into the article.reviewed event (Kafka), so the web app could not show it.

Revision ID: e3c5a7b9d1f2
Revises: d2b4e6f8a0c1
Create Date: 2026-12-08
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e3c5a7b9d1f2"
down_revision: str | None = "d2b4e6f8a0c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("review_note", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("articles", "review_note")
