from __future__ import annotations

from app import APP_VERSION
from app.config.field_compat import default_template_fields
from app.utils.date_utils import now_iso
from app.utils.hash_utils import generate_salt, hash_password
from app.utils.log_utils import get_logger


DEFAULT_TEMPLATE_NAME = "V1.0日报模板"
DEFAULT_TEMPLATE_VERSION = "2026.04.01"
SCHEMA_VERSION = "1.7"
BUSINESS_RULES_VERSION = "1.3"
DAILY_RECORD_MAINTENANCE_VERSION = "1"
FIELD_CONFIG_DEFAULTS_VERSION = "2"

DAILY_RECORD_MAINTENANCE_KEY = "daily_record_maintenance_version"
FIELD_CONFIG_DEFAULTS_KEY = "field_config_defaults_version"

LOGGER = get_logger("migrations")

DEFAULT_TEMPLATE_FIELDS = [
    (item["field_key"], item["field_label"], item["field_type"], item["is_required"], item["display_order"])
    for item in default_template_fields(include_future=False)
]


def _table_columns(conn, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def _table_column_info(conn, table_name: str) -> list[dict]:
    return [dict(row) for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()]


def _quote_identifier(identifier: str) -> str:
    return '"' + str(identifier).replace('"', '""') + '"'


def _ensure_column(conn, table_name: str, column_name: str, ddl: str) -> None:
    if column_name not in _table_columns(conn, table_name):
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {ddl}")


def _has_column(conn, table_name: str, column_name: str) -> bool:
    return column_name in _table_columns(conn, table_name)


def _ensure_app_settings_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        """
    )


def _get_app_setting(conn, key: str) -> str:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return str(row["value"] or "") if row is not None else ""


def _set_app_setting(conn, key: str, value: str) -> None:
    conn.execute(
        """
        INSERT INTO app_settings (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


def _index_exists(conn, index_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ? LIMIT 1",
        (index_name,),
    ).fetchone()
    return row is not None


def _ensure_settlement_cycle_rule_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS settlement_cycle_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rule_key TEXT UNIQUE NOT NULL,
            rule_mode TEXT NOT NULL,
            start_day INTEGER NOT NULL DEFAULT 1,
            effective_from TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            is_locked INTEGER DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            created_by TEXT DEFAULT '',
            updated_by TEXT DEFAULT ''
        );
        """
    )


def _table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
        (table_name,),
    ).fetchone()
    return row is not None


def _create_cycle_targets_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cycle_targets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            team_id INTEGER NOT NULL,
            account_manager_id INTEGER NOT NULL,
            settlement_cycle_code TEXT NOT NULL,
            settlement_cycle_rule_key TEXT NOT NULL DEFAULT '',
            target_amount REAL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(team_id, account_manager_id, settlement_cycle_rule_key, settlement_cycle_code),
            FOREIGN KEY(team_id) REFERENCES teams(id),
            FOREIGN KEY(account_manager_id) REFERENCES account_managers(id)
        );
        """
    )


def _create_weekly_targets_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS weekly_targets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            settlement_cycle_code TEXT NOT NULL,
            settlement_cycle_rule_key TEXT NOT NULL DEFAULT '',
            week_index INTEGER NOT NULL,
            week_start_date TEXT NOT NULL,
            week_end_date TEXT NOT NULL,
            team_id INTEGER NOT NULL,
            account_manager_id INTEGER NOT NULL,
            visit_target INTEGER DEFAULT 0,
            quality_visit_target INTEGER DEFAULT 0,
            repayment_target REAL DEFAULT 0,
            version INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(settlement_cycle_rule_key, settlement_cycle_code, week_index, team_id, account_manager_id),
            FOREIGN KEY(team_id) REFERENCES teams(id),
            FOREIGN KEY(account_manager_id) REFERENCES account_managers(id)
        );
        """
    )


def _has_unique_index(conn, table_name: str, fields: tuple[str, ...]) -> bool:
    for index_row in conn.execute("PRAGMA index_list({})".format(table_name)).fetchall():
        if int(index_row[2] or 0) != 1:
            continue
        index_name = str(index_row[1])
        index_fields = tuple(
            str(row[2])
            for row in conn.execute("PRAGMA index_info({})".format(_quote_identifier(index_name))).fetchall()
        )
        if index_fields == fields:
            return True
    return False


def _rebuild_cycle_targets_for_rule_snapshot(conn, fallback_rule_key: str) -> None:
    expected_fields = (
        "team_id",
        "account_manager_id",
        "settlement_cycle_rule_key",
        "settlement_cycle_code",
    )
    if (
        "settlement_cycle_rule_key" in _table_columns(conn, "cycle_targets")
        and _has_unique_index(conn, "cycle_targets", expected_fields)
    ):
        return

    backup_name = "cycle_targets_rule_snapshot_backup"
    if _table_exists(conn, backup_name):
        raise RuntimeError("检测到未完成的周期目标规则快照迁移备份表，请先联系维护人员")
    source_columns = _table_columns(conn, "cycle_targets")
    conn.execute("ALTER TABLE cycle_targets RENAME TO {}".format(_quote_identifier(backup_name)))
    _create_cycle_targets_table(conn)
    rule_key_expression = (
        "COALESCE(NULLIF(settlement_cycle_rule_key, ''), ?)"
        if "settlement_cycle_rule_key" in source_columns
        else "?"
    )
    conn.execute(
        """
        INSERT INTO cycle_targets
        (id, team_id, account_manager_id, settlement_cycle_code, settlement_cycle_rule_key,
         target_amount, created_at, updated_at)
        SELECT id, team_id, account_manager_id, settlement_cycle_code, {rule_key},
               target_amount, created_at, updated_at
        FROM {backup}
        """.format(rule_key=rule_key_expression, backup=_quote_identifier(backup_name)),
        (fallback_rule_key,),
    )
    conn.execute("DROP TABLE {}".format(_quote_identifier(backup_name)))
    LOGGER.info("已为 cycle_targets 增加结算周期规则快照")


def _rebuild_weekly_targets_for_rule_snapshot(conn, fallback_rule_key: str) -> None:
    expected_fields = (
        "settlement_cycle_rule_key",
        "settlement_cycle_code",
        "week_index",
        "team_id",
        "account_manager_id",
    )
    if (
        "settlement_cycle_rule_key" in _table_columns(conn, "weekly_targets")
        and _has_unique_index(conn, "weekly_targets", expected_fields)
    ):
        return

    backup_name = "weekly_targets_rule_snapshot_backup"
    if _table_exists(conn, backup_name):
        raise RuntimeError("检测到未完成的周目标规则快照迁移备份表，请先联系维护人员")
    source_columns = _table_columns(conn, "weekly_targets")
    conn.execute("ALTER TABLE weekly_targets RENAME TO {}".format(_quote_identifier(backup_name)))
    _create_weekly_targets_table(conn)
    rule_key_expression = (
        "COALESCE(NULLIF(settlement_cycle_rule_key, ''), ?)"
        if "settlement_cycle_rule_key" in source_columns
        else "?"
    )
    conn.execute(
        """
        INSERT INTO weekly_targets
        (id, settlement_cycle_code, settlement_cycle_rule_key, week_index, week_start_date, week_end_date,
         team_id, account_manager_id, visit_target, quality_visit_target, repayment_target, version,
         created_at, updated_at)
        SELECT id, settlement_cycle_code, {rule_key}, week_index, week_start_date, week_end_date,
               team_id, account_manager_id, visit_target, quality_visit_target, repayment_target, version,
               created_at, updated_at
        FROM {backup}
        """.format(rule_key=rule_key_expression, backup=_quote_identifier(backup_name)),
        (fallback_rule_key,),
    )
    conn.execute("DROP TABLE {}".format(_quote_identifier(backup_name)))
    LOGGER.info("已为 weekly_targets 增加结算周期规则快照")


def _rule_key_for_snapshot_date(rule_rows: list[dict], date_text: str, fallback_rule_key: str) -> str:
    candidate = fallback_rule_key
    normalized_date = str(date_text or "").strip()
    for row in rule_rows:
        effective_from = str(row.get("effective_from", "") or "")
        if effective_from and effective_from <= normalized_date:
            candidate = str(row.get("rule_key", "") or candidate)
        else:
            break
    return candidate


def _upgrade_settlement_cycle_rule_snapshots(conn) -> None:
    rule_rows = [
        dict(row)
        for row in conn.execute(
            """
            SELECT rule_key, effective_from
            FROM settlement_cycle_rules
            WHERE is_active = 1
            ORDER BY effective_from ASC, id ASC
            """
        ).fetchall()
    ]
    if not rule_rows:
        return
    fallback_rule_key = str(rule_rows[0].get("rule_key", "") or "default")

    _rebuild_cycle_targets_for_rule_snapshot(conn, fallback_rule_key)
    _rebuild_weekly_targets_for_rule_snapshot(conn, fallback_rule_key)
    _ensure_column(conn, "daily_records", "settlement_cycle_rule_key", "TEXT NOT NULL DEFAULT ''")

    daily_rows = conn.execute(
        """
        SELECT id, record_date
        FROM daily_records
        WHERE settlement_cycle_rule_key IS NULL OR settlement_cycle_rule_key = ''
        """
    ).fetchall()
    for row in daily_rows:
        rule_key = _rule_key_for_snapshot_date(rule_rows, str(row["record_date"] or ""), fallback_rule_key)
        conn.execute(
            "UPDATE daily_records SET settlement_cycle_rule_key = ? WHERE id = ?",
            (rule_key, int(row["id"])),
        )

    conn.execute(
        "UPDATE cycle_targets SET settlement_cycle_rule_key = ? "
        "WHERE settlement_cycle_rule_key IS NULL OR settlement_cycle_rule_key = ''",
        (fallback_rule_key,),
    )
    conn.execute(
        "UPDATE weekly_targets SET settlement_cycle_rule_key = ? "
        "WHERE settlement_cycle_rule_key IS NULL OR settlement_cycle_rule_key = ''",
        (fallback_rule_key,),
    )

    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_records_cycle_rule_date "
        "ON daily_records(settlement_cycle_rule_key, settlement_cycle_code, record_date)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_cycle_targets_rule_cycle "
        "ON cycle_targets(team_id, settlement_cycle_rule_key, settlement_cycle_code)"
    )
    conn.execute("DROP INDEX IF EXISTS idx_weekly_targets_unique_v1")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_weekly_targets_unique_v2 "
        "ON weekly_targets(settlement_cycle_rule_key, settlement_cycle_code, week_index, team_id, account_manager_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_weekly_targets_team_rule_cycle "
        "ON weekly_targets(team_id, settlement_cycle_rule_key, settlement_cycle_code)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_weekly_targets_manager_rule_cycle "
        "ON weekly_targets(account_manager_id, settlement_cycle_rule_key, settlement_cycle_code)"
    )
    for column_name, ddl in [
        ("rule_key", "TEXT NOT NULL DEFAULT ''"),
        ("rule_mode", "TEXT NOT NULL DEFAULT 'calendar_month'"),
        ("start_day", "INTEGER NOT NULL DEFAULT 1"),
        ("effective_from", "TEXT NOT NULL DEFAULT '1900-01-01'"),
        ("is_active", "INTEGER DEFAULT 1"),
        ("is_locked", "INTEGER DEFAULT 0"),
        ("created_at", "TEXT NOT NULL DEFAULT ''"),
        ("updated_at", "TEXT NOT NULL DEFAULT ''"),
        ("created_by", "TEXT DEFAULT ''"),
        ("updated_by", "TEXT DEFAULT ''"),
    ]:
        _ensure_column(conn, "settlement_cycle_rules", column_name, ddl)
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_settlement_cycle_rules_active
        ON settlement_cycle_rules(is_active, effective_from DESC, id DESC)
        """
    )


def _ensure_field_config_tables(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS field_definitions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            field_key TEXT UNIQUE NOT NULL,
            label TEXT NOT NULL,
            data_type TEXT NOT NULL,
            category TEXT NOT NULL,
            group_key TEXT,
            editable INTEGER DEFAULT 0,
            required INTEGER DEFAULT 0,
            default_value TEXT,
            aggregation TEXT DEFAULT 'none',
            formula_id TEXT,
            enabled INTEGER DEFAULT 1,
            system_field INTEGER DEFAULT 0,
            storage_type TEXT DEFAULT 'display_only',
            storage_column TEXT,
            created_at TEXT,
            updated_at TEXT
        );
        """
    )
    for column_name, ddl in [
        ("field_key", "TEXT NOT NULL DEFAULT ''"),
        ("label", "TEXT NOT NULL DEFAULT ''"),
        ("data_type", "TEXT NOT NULL DEFAULT 'text'"),
        ("category", "TEXT NOT NULL DEFAULT 'display'"),
        ("group_key", "TEXT"),
        ("editable", "INTEGER DEFAULT 0"),
        ("required", "INTEGER DEFAULT 0"),
        ("default_value", "TEXT"),
        ("aggregation", "TEXT DEFAULT 'none'"),
        ("formula_id", "TEXT"),
        ("enabled", "INTEGER DEFAULT 1"),
        ("system_field", "INTEGER DEFAULT 0"),
        ("storage_type", "TEXT DEFAULT 'display_only'"),
        ("storage_column", "TEXT"),
        ("created_at", "TEXT"),
        ("updated_at", "TEXT"),
    ]:
        _ensure_column(conn, "field_definitions", column_name, ddl)

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS field_page_visibility (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            field_key TEXT NOT NULL,
            page_key TEXT NOT NULL,
            visible INTEGER DEFAULT 1,
            group_key TEXT,
            display_order INTEGER DEFAULT 0,
            created_at TEXT,
            updated_at TEXT,
            UNIQUE(field_key, page_key),
            FOREIGN KEY(field_key) REFERENCES field_definitions(field_key)
        );
        """
    )
    for column_name, ddl in [
        ("field_key", "TEXT NOT NULL DEFAULT ''"),
        ("page_key", "TEXT NOT NULL DEFAULT ''"),
        ("visible", "INTEGER DEFAULT 1"),
        ("group_key", "TEXT"),
        ("display_order", "INTEGER DEFAULT 0"),
        ("created_at", "TEXT"),
        ("updated_at", "TEXT"),
    ]:
        _ensure_column(conn, "field_page_visibility", column_name, ddl)

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS view_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            template_key TEXT UNIQUE NOT NULL,
            template_name TEXT NOT NULL,
            page_key TEXT NOT NULL,
            config_json TEXT NOT NULL,
            is_default INTEGER DEFAULT 0,
            enabled INTEGER DEFAULT 1,
            created_at TEXT,
            updated_at TEXT
        );
        """
    )
    for column_name, ddl in [
        ("template_key", "TEXT NOT NULL DEFAULT ''"),
        ("template_name", "TEXT NOT NULL DEFAULT ''"),
        ("page_key", "TEXT NOT NULL DEFAULT ''"),
        ("config_json", "TEXT NOT NULL DEFAULT '{}'"),
        ("is_default", "INTEGER DEFAULT 0"),
        ("enabled", "INTEGER DEFAULT 1"),
        ("created_at", "TEXT"),
        ("updated_at", "TEXT"),
    ]:
        _ensure_column(conn, "view_templates", column_name, ddl)

    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_field_definitions_key "
        "ON field_definitions(field_key);"
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_field_page_visibility_unique "
        "ON field_page_visibility(field_key, page_key);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_field_page_visibility_page "
        "ON field_page_visibility(page_key, display_order);"
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_view_templates_key "
        "ON view_templates(template_key);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_view_templates_page "
        "ON view_templates(page_key, is_default DESC, enabled DESC);"
    )
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_field_definitions_no_delete_system
        BEFORE DELETE ON field_definitions
        WHEN OLD.system_field = 1
        BEGIN
            SELECT RAISE(ABORT, 'system field cannot be deleted');
        END;
        """
    )


def _ensure_dynamic_metric_value_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_metric_values (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER NOT NULL,
            field_key TEXT NOT NULL,
            value_number REAL,
            value_text TEXT,
            created_at TEXT,
            updated_at TEXT,
            UNIQUE(record_id, field_key),
            FOREIGN KEY(record_id) REFERENCES daily_records(id) ON DELETE CASCADE,
            FOREIGN KEY(field_key) REFERENCES field_definitions(field_key)
        );
        """
    )
    for column_name, ddl in [
        ("record_id", "INTEGER NOT NULL DEFAULT 0"),
        ("field_key", "TEXT NOT NULL DEFAULT ''"),
        ("value_number", "REAL"),
        ("value_text", "TEXT"),
        ("created_at", "TEXT"),
        ("updated_at", "TEXT"),
    ]:
        _ensure_column(conn, "daily_metric_values", column_name, ddl)

    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_daily_metric_values_unique "
        "ON daily_metric_values(record_id, field_key);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_metric_values_record "
        "ON daily_metric_values(record_id);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_metric_values_field "
        "ON daily_metric_values(field_key);"
    )


def _ensure_config_pack_tables(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS config_pack_state (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            current_pack_id TEXT,
            current_pack_version TEXT,
            imported_at TEXT,
            imported_by TEXT,
            import_mode TEXT,
            source_file TEXT,
            health_status TEXT,
            notes TEXT
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_config_pack_state_imported_at "
        "ON config_pack_state(imported_at DESC, id DESC);"
    )


def _migrate_legacy_daily_records(conn) -> None:
    """将旧版本字段尽量映射到 V1.0 字段，避免升级后索引或查询失效。"""

    if not _has_column(conn, "daily_records", "id"):
        return

    # 旧字段 date -> 新字段 record_date
    if _has_column(conn, "daily_records", "date"):
        conn.execute(
            """
            UPDATE daily_records
            SET record_date = date
            WHERE (record_date IS NULL OR record_date = '')
              AND date IS NOT NULL
              AND date != ''
            """
        )

    # 旧字段 team -> team_name_snapshot
    if _has_column(conn, "daily_records", "team"):
        conn.execute(
            """
            UPDATE daily_records
            SET team_name_snapshot = team
            WHERE (team_name_snapshot IS NULL OR team_name_snapshot = '')
              AND team IS NOT NULL
              AND team != ''
            """
        )

    # 旧字段 manager_name 尽量拆分到快照字段（旧数据无法明确区分角色）
    if _has_column(conn, "daily_records", "manager_name"):
        conn.execute(
            """
            UPDATE daily_records
            SET account_manager_name_snapshot = manager_name
            WHERE (account_manager_name_snapshot IS NULL OR account_manager_name_snapshot = '')
              AND manager_name IS NOT NULL
              AND manager_name != ''
            """
        )
        conn.execute(
            """
            UPDATE daily_records
            SET team_manager_name_snapshot = manager_name
            WHERE (team_manager_name_snapshot IS NULL OR team_manager_name_snapshot = '')
              AND manager_name IS NOT NULL
              AND manager_name != ''
            """
        )

    # 确保关键键值不为空，避免唯一索引创建失败。
    conn.execute(
        """
        UPDATE daily_records
        SET record_date = COALESCE(NULLIF(record_date, ''), '1970-01-01')
        """
    )
    conn.execute(
        """
        UPDATE daily_records
        SET team_id = COALESCE(team_id, 0)
        """
    )
    conn.execute(
        """
        UPDATE daily_records
        SET account_manager_id = -id
        WHERE account_manager_id IS NULL OR account_manager_id = 0
        """
    )
    conn.execute(
        """
        UPDATE daily_records
        SET record_id = 'migrated-' || id
        WHERE record_id IS NULL OR record_id = ''
        """
    )
    conn.execute(
        """
        UPDATE daily_records
        SET business_key = COALESCE(
            NULLIF(business_key, ''),
            COALESCE(record_date, '') || '|' || COALESCE(region, '') || '|' || COALESCE(team_name_snapshot, '') || '|' || COALESCE(account_manager_name_snapshot, '')
        )
        """
    )


def _normalize_daily_record_cycle_codes(conn) -> None:
    """仅为缺失周期编码的历史日报补齐旧版周期编码。

    已有编码属于历史快照，绝不在迁移时按当前结算规则重算。
    对旧库中缺失编码的数据，继续按旧版 29 日至次月 28 日规则补齐，
    以便与自动锁定的 legacy_29 配置保持一致。
    """
    if not _has_column(conn, "daily_records", "settlement_cycle_code"):
        return
    if not _has_column(conn, "daily_records", "record_date"):
        return

    conn.execute(
        """
        UPDATE daily_records
        SET settlement_cycle_code = CASE
                WHEN record_date IS NULL OR record_date = '' THEN settlement_cycle_code
                WHEN CAST(strftime('%d', record_date) AS INTEGER) >= 29
                    THEN strftime('%Y-%m', date(record_date, 'start of month', '+1 month')) || '期'
                ELSE strftime('%Y-%m', date(record_date)) || '期'
            END
        WHERE settlement_cycle_code IS NULL OR settlement_cycle_code = ''
        """
    )


def _deduplicate_for_unique_daily_key(conn) -> None:
    """按 V1 唯一键去重，保留同键的最新一条（id 最大）。"""

    duplicate = conn.execute(
        """
        SELECT 1
        FROM daily_records
        GROUP BY record_date, team_id, account_manager_id
        HAVING COUNT(1) > 1
        LIMIT 1
        """
    ).fetchone()
    if duplicate is None:
        return

    source_columns = _table_column_info(conn, "daily_records")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_records_migration_backup AS
        SELECT *
        FROM daily_records
        WHERE 1 = 0
        """
    )

    backup_columns = _table_columns(conn, "daily_records_migration_backup")
    for column in source_columns:
        column_name = str(column["name"])
        if column_name in backup_columns:
            continue
        column_type = str(column.get("type") or "").strip() or "TEXT"
        conn.execute(
            "ALTER TABLE daily_records_migration_backup "
            f"ADD COLUMN {_quote_identifier(column_name)} {column_type}"
        )
        backup_columns.add(column_name)

    insert_columns = [str(column["name"]) for column in source_columns if str(column["name"]) in backup_columns]
    column_sql = ", ".join(_quote_identifier(column) for column in insert_columns)
    conn.execute(
        f"""
        INSERT INTO daily_records_migration_backup ({column_sql})
        SELECT {column_sql}
        FROM daily_records
        WHERE id IN (
            SELECT d.id
            FROM daily_records d
            JOIN (
                SELECT record_date, team_id, account_manager_id, MAX(id) AS keep_id
                FROM daily_records
                GROUP BY record_date, team_id, account_manager_id
            ) k
              ON d.record_date = k.record_date
             AND d.team_id = k.team_id
             AND d.account_manager_id = k.account_manager_id
            WHERE d.id != k.keep_id
        )
        """
    )

    backup_count = conn.execute(
        "SELECT COUNT(1) AS c FROM daily_records_migration_backup"
    ).fetchone()["c"]
    if int(backup_count) > 0:
        LOGGER.warning("迁移检测到重复记录，已备份到 daily_records_migration_backup，数量=%s", backup_count)

    conn.execute(
        """
        DELETE FROM daily_records
        WHERE id NOT IN (
            SELECT MAX(id)
            FROM daily_records
            GROUP BY record_date, team_id, account_manager_id
        )
        """
    )


def run_migrations(db_manager) -> None:
    LOGGER.info("开始执行数据库迁移")
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        _ensure_app_settings_table(conn)

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                region TEXT NOT NULL,
                team_name TEXT NOT NULL,
                team_manager_name TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(region, team_name, team_manager_name)
            );
            """
        )
        _ensure_column(conn, "teams", "is_active", "INTEGER DEFAULT 1")
        conn.execute("UPDATE teams SET is_active = 1 WHERE is_active IS NULL")

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS account_managers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team_id INTEGER NOT NULL,
                account_manager_name TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(team_id, account_manager_name),
                FOREIGN KEY(team_id) REFERENCES teams(id)
            );
            """
        )

        _create_cycle_targets_table(conn)
        _create_weekly_targets_table(conn)
        _ensure_column(conn, "cycle_targets", "settlement_cycle_rule_key", "TEXT NOT NULL DEFAULT ''")
        for column_name, ddl in [
            ("settlement_cycle_code", "TEXT NOT NULL DEFAULT ''"),
            ("settlement_cycle_rule_key", "TEXT NOT NULL DEFAULT ''"),
            ("week_index", "INTEGER NOT NULL DEFAULT 0"),
            ("week_start_date", "TEXT NOT NULL DEFAULT ''"),
            ("week_end_date", "TEXT NOT NULL DEFAULT ''"),
            ("team_id", "INTEGER NOT NULL DEFAULT 0"),
            ("account_manager_id", "INTEGER NOT NULL DEFAULT 0"),
            ("visit_target", "INTEGER DEFAULT 0"),
            ("quality_visit_target", "INTEGER DEFAULT 0"),
            ("repayment_target", "REAL DEFAULT 0"),
            ("version", "INTEGER DEFAULT 1"),
            ("created_at", "TEXT NOT NULL DEFAULT ''"),
            ("updated_at", "TEXT NOT NULL DEFAULT ''"),
        ]:
            _ensure_column(conn, "weekly_targets", column_name, ddl)

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id TEXT UNIQUE NOT NULL,
                business_key TEXT DEFAULT '',
                record_date TEXT NOT NULL,
                region TEXT NOT NULL,
                team_id INTEGER NOT NULL DEFAULT 0,
                team_name_snapshot TEXT NOT NULL DEFAULT '',
                team_manager_name_snapshot TEXT NOT NULL DEFAULT '',
                account_manager_id INTEGER NOT NULL DEFAULT 0,
                account_manager_name_snapshot TEXT NOT NULL DEFAULT '',
                settlement_cycle_code TEXT NOT NULL DEFAULT '',
                repayment_amount_daily REAL DEFAULT 0,
                loan_amount_daily REAL DEFAULT 0,
                intention_daily INTEGER DEFAULT 0,
                wechat_count_daily INTEGER DEFAULT 0,
                visit_count_daily INTEGER DEFAULT 0,
                invalid_visit_count_daily INTEGER DEFAULT 0,
                signing_count_daily INTEGER DEFAULT 0,
                quality_visit_count_daily INTEGER DEFAULT 0,
                approval_customer_count_daily INTEGER DEFAULT 0,
                repayment_customer_count_daily INTEGER DEFAULT 0,
                debt_case_submit_count_daily INTEGER DEFAULT 0,
                debt_case_repayment_count_daily INTEGER DEFAULT 0,
                debt_case_repayment_amount_daily REAL DEFAULT 0,
                large_order_repayment_count_daily INTEGER DEFAULT 0,
                large_order_repayment_amount_daily REAL DEFAULT 0,
                four_star_customer_count_daily INTEGER DEFAULT 0,
                five_star_customer_count_daily INTEGER DEFAULT 0,
                remark TEXT,
                version INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                template_version TEXT NOT NULL,
                record_hash TEXT NOT NULL,
                source_type TEXT DEFAULT 'local',
                source_file TEXT
            );
            """
        )

        for column_name, ddl in [
            ("record_date", "TEXT"),
            ("business_key", "TEXT DEFAULT ''"),
            ("team_id", "INTEGER DEFAULT 0"),
            ("team_name_snapshot", "TEXT DEFAULT ''"),
            ("team_manager_name_snapshot", "TEXT DEFAULT ''"),
            ("account_manager_id", "INTEGER DEFAULT 0"),
            ("account_manager_name_snapshot", "TEXT DEFAULT ''"),
            ("settlement_cycle_code", "TEXT DEFAULT ''"),
            ("settlement_cycle_rule_key", "TEXT NOT NULL DEFAULT ''"),
            ("repayment_amount_daily", "REAL DEFAULT 0"),
            ("loan_amount_daily", "REAL DEFAULT 0"),
            ("intention_daily", "INTEGER DEFAULT 0"),
            ("wechat_count_daily", "INTEGER DEFAULT 0"),
            ("visit_count_daily", "INTEGER DEFAULT 0"),
            ("invalid_visit_count_daily", "INTEGER DEFAULT 0"),
            ("signing_count_daily", "INTEGER DEFAULT 0"),
            ("quality_visit_count_daily", "INTEGER DEFAULT 0"),
            ("approval_customer_count_daily", "INTEGER DEFAULT 0"),
            ("repayment_customer_count_daily", "INTEGER DEFAULT 0"),
            ("debt_case_submit_count_daily", "INTEGER DEFAULT 0"),
            ("debt_case_repayment_count_daily", "INTEGER DEFAULT 0"),
            ("debt_case_repayment_amount_daily", "REAL DEFAULT 0"),
            ("large_order_repayment_count_daily", "INTEGER DEFAULT 0"),
            ("large_order_repayment_amount_daily", "REAL DEFAULT 0"),
            ("four_star_customer_count_daily", "INTEGER DEFAULT 0"),
            ("five_star_customer_count_daily", "INTEGER DEFAULT 0"),
        ]:
            _ensure_column(conn, "daily_records", column_name, ddl)

        daily_maintenance_required = (
            _get_app_setting(conn, DAILY_RECORD_MAINTENANCE_KEY) != DAILY_RECORD_MAINTENANCE_VERSION
            or not _index_exists(conn, "idx_daily_records_unique_v1")
        )
        if daily_maintenance_required:
            cursor.execute("DROP INDEX IF EXISTS idx_daily_records_unique_v1")
            _migrate_legacy_daily_records(conn)
            _normalize_daily_record_cycle_codes(conn)
            _deduplicate_for_unique_daily_key(conn)
            _set_app_setting(conn, DAILY_RECORD_MAINTENANCE_KEY, DAILY_RECORD_MAINTENANCE_VERSION)
        else:
            LOGGER.debug("日报历史维护已完成，跳过重复规范化与去重")
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_daily_records_unique_v1 "
            "ON daily_records(team_id, account_manager_id, record_date);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_daily_records_record_date ON daily_records(record_date);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_daily_records_settlement_cycle_code ON daily_records(settlement_cycle_code);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_daily_records_cycle_date ON daily_records(settlement_cycle_code, record_date);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_account_managers_team ON account_managers(team_id, is_active);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_teams_active ON teams(is_active, updated_at DESC, id DESC);"
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS admin_users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS import_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                import_time TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_path TEXT,
                export_id TEXT,
                team_name TEXT,
                settlement_cycle_code TEXT,
                template_version TEXT,
                result TEXT NOT NULL,
                message TEXT,
                affected_record_count INTEGER DEFAULT 0,
                log_type TEXT DEFAULT 'import',
                operator TEXT,
                recognized_summary TEXT,
                final_team TEXT,
                range_start TEXT,
                range_end TEXT,
                replaced_member_count INTEGER DEFAULT 0,
                replaced_record_count INTEGER DEFAULT 0
            );
            """
        )
        _ensure_column(conn, "import_logs", "team_name", "TEXT")
        _ensure_column(conn, "import_logs", "settlement_cycle_code", "TEXT")
        _ensure_column(conn, "import_logs", "log_type", "TEXT DEFAULT 'import'")
        _ensure_column(conn, "import_logs", "operator", "TEXT")
        _ensure_column(conn, "import_logs", "recognized_summary", "TEXT")
        _ensure_column(conn, "import_logs", "final_team", "TEXT")
        _ensure_column(conn, "import_logs", "range_start", "TEXT")
        _ensure_column(conn, "import_logs", "range_end", "TEXT")
        _ensure_column(conn, "import_logs", "replaced_member_count", "INTEGER DEFAULT 0")
        _ensure_column(conn, "import_logs", "replaced_record_count", "INTEGER DEFAULT 0")
        conn.execute("UPDATE import_logs SET log_type = 'import' WHERE log_type IS NULL OR log_type = ''")
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_import_logs_import_time ON import_logs(import_time);"
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                template_name TEXT NOT NULL,
                template_version TEXT UNIQUE NOT NULL,
                is_active INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS template_fields (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                template_id INTEGER NOT NULL,
                field_key TEXT NOT NULL,
                field_label TEXT NOT NULL,
                field_type TEXT NOT NULL,
                is_required INTEGER DEFAULT 0,
                display_order INTEGER DEFAULT 0,
                FOREIGN KEY(template_id) REFERENCES templates(id)
            );
            """
        )

        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS admin_action_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action_type TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT,
                operator TEXT NOT NULL,
                action_time TEXT NOT NULL,
                before_snapshot TEXT,
                after_snapshot TEXT,
                note TEXT
            );
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_admin_action_logs_time ON admin_action_logs(action_time DESC, id DESC);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_admin_action_logs_target ON admin_action_logs(target_type, target_id);"
        )

        _ensure_field_config_tables(conn)
        _ensure_dynamic_metric_value_table(conn)
        _ensure_settlement_cycle_rule_table(conn)
        _ensure_config_pack_tables(conn)
        _bootstrap_defaults(conn)
        _upgrade_settlement_cycle_rule_snapshots(conn)
        conn.commit()
    LOGGER.info("数据库迁移完成，schema_version=%s business_rules_version=%s", SCHEMA_VERSION, BUSINESS_RULES_VERSION)


def _bootstrap_settlement_cycle_rule(conn, now: str) -> None:
    existing = conn.execute(
        "SELECT id FROM settlement_cycle_rules WHERE is_active = 1 LIMIT 1"
    ).fetchone()
    if existing is not None:
        return

    has_existing_data = False
    for table_name in ("daily_records", "weekly_targets", "cycle_targets"):
        row = conn.execute("SELECT 1 FROM {} LIMIT 1".format(table_name)).fetchone()
        if row is not None:
            has_existing_data = True
            break

    if has_existing_data:
        rule_key = "legacy_29"
        rule_mode = "legacy_29"
        start_day = 29
        is_locked = 1
        created_by = "migration"
    else:
        rule_key = "initial_calendar_month"
        rule_mode = "calendar_month"
        start_day = 1
        is_locked = 0
        created_by = "system"

    conn.execute(
        """
        INSERT INTO settlement_cycle_rules
        (rule_key, rule_mode, start_day, effective_from, is_active, is_locked,
         created_at, updated_at, created_by, updated_by)
        VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
        """,
        (
            rule_key,
            rule_mode,
            start_day,
            "1900-01-01",
            is_locked,
            now,
            now,
            created_by,
            created_by,
        ),
    )
    LOGGER.info("初始化结算周期规则 mode=%s start_day=%s locked=%s", rule_mode, start_day, is_locked)


def _bootstrap_defaults(conn) -> None:
    now = now_iso()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(1) AS c FROM admin_users")
    if cursor.fetchone()["c"] == 0:
        salt = generate_salt()
        password_hash = hash_password("admin123", salt)
        cursor.execute(
            """
            INSERT INTO admin_users (username, password_hash, salt, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("admin", password_hash, salt, now, now),
        )

    defaults = {
        "company_name": "示例公司",
        "default_export_dir": "",
        "app_version": APP_VERSION,
        "strict_template_mode": "1",
        "view_scale_mode": "auto",
        "view_scale_factor": "1.00",
        "schema_version": SCHEMA_VERSION,
        "business_rules_version": BUSINESS_RULES_VERSION,
    }
    for key, value in defaults.items():
        cursor.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)", (key, value))

    cursor.execute("SELECT id, template_version FROM templates WHERE template_version = ?", (DEFAULT_TEMPLATE_VERSION,))
    tpl = cursor.fetchone()
    if tpl is None:
        cursor.execute(
            """
            INSERT INTO templates (template_name, template_version, is_active, created_at)
            VALUES (?, ?, 0, ?)
            """,
            (DEFAULT_TEMPLATE_NAME, DEFAULT_TEMPLATE_VERSION, now),
        )
        template_id = int(cursor.lastrowid)
    else:
        template_id = int(tpl["id"])

    existing_field_keys = {
        str(row["field_key"])
        for row in cursor.execute(
            "SELECT field_key FROM template_fields WHERE template_id = ?",
            (template_id,),
        ).fetchall()
    }
    for field_key, field_label, field_type, is_required, display_order in DEFAULT_TEMPLATE_FIELDS:
        if field_key in existing_field_keys:
            cursor.execute(
                """
                UPDATE template_fields
                SET field_label = ?, field_type = ?, is_required = ?, display_order = ?
                WHERE template_id = ? AND field_key = ?
                """,
                (field_label, field_type, is_required, display_order, template_id, field_key),
            )
            continue
        cursor.execute(
            """
            INSERT INTO template_fields
            (template_id, field_key, field_label, field_type, is_required, display_order)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (template_id, field_key, field_label, field_type, is_required, display_order),
        )

    active = cursor.execute("SELECT id, template_version FROM templates WHERE is_active = 1 LIMIT 1").fetchone()
    if active is None:
        cursor.execute("UPDATE templates SET is_active = 0")
        cursor.execute("UPDATE templates SET is_active = 1 WHERE id = ?", (template_id,))
        active_version = DEFAULT_TEMPLATE_VERSION
    else:
        active_version = str(active["template_version"])

    cursor.execute(
        "INSERT INTO app_settings (key, value) VALUES ('template_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (active_version,),
    )
    cursor.execute(
        "INSERT INTO app_settings (key, value) VALUES ('current_template_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (active_version,),
    )
    cursor.execute(
        "INSERT INTO app_settings (key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SCHEMA_VERSION,),
    )
    cursor.execute(
        "INSERT INTO app_settings (key, value) VALUES ('business_rules_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (BUSINESS_RULES_VERSION,),
    )

    existing_team_id_raw = _get_app_setting(conn, "current_team_id")
    valid_current_team_id = 0
    try:
        parsed_current = int(existing_team_id_raw)
    except (TypeError, ValueError):
        parsed_current = 0
    if parsed_current > 0:
        active_current = cursor.execute(
            "SELECT id FROM teams WHERE id = ? AND is_active = 1 LIMIT 1",
            (parsed_current,),
        ).fetchone()
        if active_current is not None:
            valid_current_team_id = int(active_current["id"])

    if valid_current_team_id <= 0:
        team_row = cursor.execute(
            "SELECT id FROM teams WHERE is_active = 1 ORDER BY id LIMIT 1"
        ).fetchone()
        team_id = int(team_row["id"]) if team_row is not None else 0
        cursor.execute(
            "INSERT INTO app_settings (key, value) VALUES ('current_team_id', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(team_id),),
        )

    _bootstrap_settlement_cycle_rule(conn, now)

    if _get_app_setting(conn, FIELD_CONFIG_DEFAULTS_KEY) != FIELD_CONFIG_DEFAULTS_VERSION:
        from app.fields.field_config_service import bootstrap_default_field_config

        field_config_result = bootstrap_default_field_config(conn)
        _set_app_setting(conn, FIELD_CONFIG_DEFAULTS_KEY, FIELD_CONFIG_DEFAULTS_VERSION)
        LOGGER.info(
            "字段配置默认值同步完成 fields=%s visibility=%s templates=%s inserted_fields=%s inserted_visibility=%s inserted_templates=%s",
            field_config_result.get("field_count"),
            field_config_result.get("visibility_count"),
            field_config_result.get("template_count"),
            field_config_result.get("inserted_fields"),
            field_config_result.get("inserted_visibility"),
            field_config_result.get("inserted_templates"),
        )
    else:
        from app.fields.field_config_service import repair_missing_system_formula_ids

        repaired_formula_ids = repair_missing_system_formula_ids(conn)
        if repaired_formula_ids:
            LOGGER.info("Repaired missing system formula ids count=%s", repaired_formula_ids)
        LOGGER.debug("字段配置默认值已同步，跳过重复写入")
