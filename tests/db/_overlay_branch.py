"""WOOWTECH overlay：上游 migration 測試比對 revision 時略過 MCP profiles 分支。

上游測試從 head 退到某個上游 revision 時，overlay 分支的 ``zb4c5d6e7f80``
不是那個 revision 的後代，會留在 ``alembic_version``；比對前先把它拿掉。
"""

from __future__ import annotations

from sqlalchemy.engine import Engine

from omnigent.db.utils import _get_current_db_revision

OVERLAY_REVISIONS = frozenset({"za3b4c5d6e7f", "zb4c5d6e7f80"})


def upstream_revision(engine: Engine) -> str | tuple[str, ...] | None:
    """
    Return the current revision with the overlay's MCP profile branch left out.

    :param engine: SQLAlchemy engine bound to the migrated database.
    :returns: The same shape as ``_get_current_db_revision`` for upstream rows.
    """
    current = _get_current_db_revision(engine)
    if not isinstance(current, tuple):
        return current
    upstream = tuple(revision for revision in current if revision not in OVERLAY_REVISIONS)
    return upstream[0] if len(upstream) == 1 else upstream
