"""Merge the WOOWTECH MCP profile branch with the upstream v0.25.0 head.

Revision ID: zc5d6e7f8091
Revises: 6f11a0d98172, zb4c5d6e7f80

The 0.23.0 overlay released its databases at ``zb4c5d6e7f80`` (MCP profiles
joined with v0.23.0's head ``ffeec66eadb5``). Upstream v0.24/v0.25 continue from
``ffeec66eadb5``, so those databases must still receive every upstream revision.
Keeping ``zb4c5d6e7f80`` where it was and joining the two heads here lets Alembic
apply the missing upstream branch; re-parenting it would mark those upstream
revisions as already applied.

Upgrade and downgrade only reconcile Alembic's version rows; the merge itself
changes no application schema or data.
"""

from __future__ import annotations

revision: str = "zc5d6e7f8091"
down_revision: tuple[str, ...] = ("6f11a0d98172", "zb4c5d6e7f80")
branch_labels: tuple[str, ...] | None = None
depends_on: tuple[str, ...] | None = None


def upgrade() -> None:
    """Join the independently applied parent revisions."""


def downgrade() -> None:
    """Restore both parent version markers without undoing either schema."""
