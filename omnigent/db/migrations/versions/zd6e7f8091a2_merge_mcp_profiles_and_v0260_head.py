"""Merge the WOOWTECH MCP profile branch with the upstream v0.26.0 head.

Revision ID: zd6e7f8091a2
Revises: oe1a2b3c4d5f, zc5d6e7f8091

The 0.25.0 overlay released its databases at ``zc5d6e7f8091`` (MCP profiles
joined with v0.25.0's head ``6f11a0d98172``). Upstream v0.26 continues from
``6f11a0d98172``, so those databases must still receive every upstream revision.
Keeping ``zc5d6e7f8091`` where it was and joining the two heads here lets Alembic
apply the missing upstream branch; re-parenting it would mark those upstream
revisions as already applied.

Upgrade and downgrade only reconcile Alembic's version rows; the merge itself
changes no application schema or data.
"""

from __future__ import annotations

revision: str = "zd6e7f8091a2"
down_revision: tuple[str, ...] = ("oe1a2b3c4d5f", "zc5d6e7f8091")
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    """Join the independently applied parent revisions."""


def downgrade() -> None:
    """Restore both parent version markers without undoing either schema."""
