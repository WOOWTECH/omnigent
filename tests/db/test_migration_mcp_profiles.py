"""MCP profiles upgrade from every released base without a second head."""

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.script import ScriptDirectory

from omnigent.db.utils import _build_alembic_config

_HEAD = "zd6e7f8091a2"
_MCP_PROFILES = "za3b4c5d6e7f"
# 0.21.0 的 head：overlay 的 MCP profiles 與上游 0.22／0.23 都從這裡分出去。
_V0210_HEAD = "d0a1f879a01d"
# 上游 v0.23.0 的 head；上游 0.24／0.25 從這裡往下長。
_V0230_HEAD = "ffeec66eadb5"
# 0.23.0 overlay 發出去的 DB 停在這個 merge revision。
_V0230_OVERLAY_HEAD = "zb4c5d6e7f80"
_V0240_HEAD = "47d3e8fc3e25"
_V0250_HEAD = "6f11a0d98172"
# 0.25.0 overlay 發出去的 DB 停在這個 merge revision；上游 0.26 從 _V0250_HEAD 往下長。
_V0250_OVERLAY_HEAD = "zc5d6e7f8091"
_V0260_HEAD = "oe1a2b3c4d5f"
# 上游 0.24／0.25 新增的表，從 overlay 舊版升上來時一定要建出來。
_V025_TABLES = {"workflow_shares", "project_tickets", "project_identities", "beta_factory_docs"}
# 上游 0.26 只新增這個 index，0.25.0 overlay 的 DB 升上來也要補建。
_V026_INDEX = ("omnigent_conversation_metadata", "ix_conversation_metadata_external_session_id")


def _assert_profiles_table(engine: sa.Engine) -> None:
    inspector = sa.inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("mcp_server_profiles")}
    assert {"account_generation", "token_hash", "revoked_at"} <= columns
    assert "password" not in columns and "token" not in columns
    assert any(
        index["unique"] and index["column_names"] == ["workspace_id", "token_hash"]
        for index in inspector.get_indexes("mcp_server_profiles")
    )


def _version_rows(engine: sa.Engine) -> set[str]:
    with engine.connect() as conn:
        return {row[0] for row in conn.execute(sa.text("SELECT version_num FROM alembic_version"))}


def test_single_head_merges_mcp_profiles_with_upstream() -> None:
    script = ScriptDirectory.from_config(_build_alembic_config("sqlite://"))
    assert script.get_heads() == [_HEAD]
    assert set(script.get_revision(_HEAD).down_revision) == {_V0260_HEAD, _V0250_OVERLAY_HEAD}
    # 已發布的 overlay DB 停在 za3b4c5d6e7f／zb4c5d6e7f80／zc5d6e7f8091；它們的父節點不能改。
    assert set(script.get_revision(_V0250_OVERLAY_HEAD).down_revision) == {
        _V0250_HEAD,
        _V0230_OVERLAY_HEAD,
    }
    assert set(script.get_revision(_V0230_OVERLAY_HEAD).down_revision) == {
        _V0230_HEAD,
        _MCP_PROFILES,
    }
    assert script.get_revision(_MCP_PROFILES).down_revision == _V0210_HEAD


@pytest.mark.parametrize(
    "released_base",
    [
        pytest.param(_V0250_OVERLAY_HEAD, id="woowtech-0.25.0-mcp"),
        pytest.param(_V0230_OVERLAY_HEAD, id="woowtech-0.23.0-mcp"),
        pytest.param(_MCP_PROFILES, id="woowtech-0.21.0-mcp"),
        pytest.param(_V0260_HEAD, id="upstream-0.26.0"),
        pytest.param(_V0250_HEAD, id="upstream-0.25.0"),
        pytest.param(_V0240_HEAD, id="upstream-0.24.0"),
        pytest.param(_V0230_HEAD, id="upstream-0.23.0"),
        pytest.param(_V0210_HEAD, id="upstream-0.21.0"),
    ],
)
def test_upgrade_from_released_base_reaches_both_schemas(
    tmp_path: Path, released_base: str
) -> None:
    uri = f"sqlite:///{tmp_path}/migration.db"
    config = _build_alembic_config(uri)
    command.upgrade(config, released_base)
    command.upgrade(config, "head")
    engine = sa.create_engine(uri)
    try:
        _assert_profiles_table(engine)
        # 上游 0.22～0.26 的表與 index 也要建出來（overlay 舊版的 DB 不能跳過這段）。
        tables = set(sa.inspect(engine).get_table_names())
        assert {"memories", "inbox_items", "workflows", "scheduled_task_shares"} <= tables
        assert tables >= _V025_TABLES
        assert sa.inspect(engine).has_index(*_V026_INDEX)
        assert _version_rows(engine) == {_HEAD}
    finally:
        engine.dispose()


def test_mcp_profiles_downgrade_and_reupgrade(tmp_path: Path) -> None:
    uri = f"sqlite:///{tmp_path}/migration.db"
    config = _build_alembic_config(uri)
    command.upgrade(config, "head")
    engine = sa.create_engine(uri)
    try:
        _assert_profiles_table(engine)
        # 退到上游 0.23.0 head：它的後代（上游 0.24／0.25 與兩個 merge revision）都拿掉，
        # MCP profiles 那條分支留著；再升到 zb4c5d6e7f80 就是 0.23.0 overlay 的版本列。
        command.downgrade(config, _V0230_HEAD)
        assert _version_rows(engine) == {_V0230_HEAD, _MCP_PROFILES}
        assert not _V025_TABLES & set(sa.inspect(engine).get_table_names())
        _assert_profiles_table(engine)
        command.upgrade(config, _V0230_OVERLAY_HEAD)
        assert _version_rows(engine) == {_V0230_OVERLAY_HEAD}
        # 再退到兩條分支共同的 0.21.0 head：MCP profiles 與上游 0.22 以後的表都要拿掉。
        command.downgrade(config, _V0210_HEAD)
        assert not sa.inspect(engine).has_table("mcp_server_profiles")
        assert not sa.inspect(engine).has_table("memories")
        command.upgrade(config, "head")
        _assert_profiles_table(engine)
        assert set(sa.inspect(engine).get_table_names()) >= _V025_TABLES
    finally:
        engine.dispose()
