from __future__ import annotations

"""Regression tests covering confirmed bugs fixed during code review."""

import json
import math
import shutil
import sqlite3
import sys
import tempfile
from datetime import date
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _assert_close(actual, expected, message: str) -> None:
    _assert(actual is not None, f"{message}: got None")
    _assert(abs(float(actual) - float(expected)) < 1e-6, f"{message}: expected {expected}, got {actual}")


def _build_core_services(db):
    from app.db.repositories import (
        AccountManagerRepository,
        AdminActionLogRepository,
        AdminUserRepository,
        CycleTargetRepository,
        DailyRecordRepository,
        ImportLogRepository,
        SettlementCycleRuleRepository,
        SettingsRepository,
        TeamRepository,
        TemplateRepository,
    )
    from app.fields.config_pack_service import ConfigPackService
    from app.fields.field_value_service import FieldValueService
    from app.services.admin_action_log_service import AdminActionLogService
    from app.services.admin_data_service import AdminDataService
    from app.services.auth_service import AuthService
    from app.services.excel_service import ExcelService
    from app.services.export_service import ExportService
    from app.services.field_admin_config_service import FieldAdminConfigService
    from app.services.import_service import ImportService
    from app.services.legacy_migration_service import LegacyMigrationService
    from app.services.record_service import RecordService
    from app.services.settlement_cycle_service import SettlementCycleService
    from app.services.settings_service import SettingsService
    from app.services.summary_service import SummaryService
    from app.services.team_service import TeamService
    from app.services.template_service import TemplateService

    settings_service = SettingsService(SettingsRepository(db))
    template_service = TemplateService(TemplateRepository(db), settings_service)
    admin_log_service = AdminActionLogService(AdminActionLogRepository(db))
    cycle_service = SettlementCycleService(SettlementCycleRuleRepository(db), admin_action_log_service=admin_log_service)
    team_repo = TeamRepository(db)
    am_repo = AccountManagerRepository(db)
    target_repo = CycleTargetRepository(db)
    record_repo = DailyRecordRepository(db)
    import_log_repo = ImportLogRepository(db)
    field_value_service = FieldValueService(db)

    team_service = TeamService(team_repo, am_repo, target_repo, settings_service, settlement_cycle_service=cycle_service)
    record_service = RecordService(
        record_repo=record_repo,
        team_repo=team_repo,
        account_manager_repo=am_repo,
        cycle_target_repo=target_repo,
        template_service=template_service,
        field_value_service=field_value_service,
        settlement_cycle_service=cycle_service,
    )
    export_service = ExportService(
        record_service=record_service,
        team_service=team_service,
        template_service=template_service,
        settings_service=settings_service,
        settlement_cycle_service=cycle_service,
    )
    import_service = ImportService(
        record_repo=record_repo,
        import_log_repo=import_log_repo,
        settings_service=settings_service,
        template_service=template_service,
        record_service=record_service,
        team_service=team_service,
        team_repo=team_repo,
        account_manager_repo=am_repo,
        settlement_cycle_service=cycle_service,
    )
    summary_service = SummaryService(
        record_repo=record_repo,
        cycle_target_repo=target_repo,
        import_log_repo=import_log_repo,
        settlement_cycle_service=cycle_service,
    )
    excel_service = ExcelService(db_manager=db, settlement_cycle_service=cycle_service)
    admin_data_service = AdminDataService(record_repo, team_repo, am_repo, record_service, admin_log_service)
    legacy_migration_service = LegacyMigrationService(db, template_service, record_service, settlement_cycle_service=cycle_service)
    auth_service = AuthService(AdminUserRepository(db))
    field_admin_service = FieldAdminConfigService(db, admin_action_log_service=admin_log_service)
    config_pack_service = ConfigPackService(db, settings_service=settings_service, admin_action_log_service=admin_log_service)

    return {
        "settings_service": settings_service,
        "template_service": template_service,
        "cycle_service": cycle_service,
        "team_repo": team_repo,
        "am_repo": am_repo,
        "target_repo": target_repo,
        "record_repo": record_repo,
        "import_log_repo": import_log_repo,
        "field_value_service": field_value_service,
        "team_service": team_service,
        "record_service": record_service,
        "export_service": export_service,
        "import_service": import_service,
        "summary_service": summary_service,
        "excel_service": excel_service,
        "admin_data_service": admin_data_service,
        "legacy_migration_service": legacy_migration_service,
        "auth_service": auth_service,
        "field_admin_service": field_admin_service,
        "config_pack_service": config_pack_service,
    }


def _test_date_utils_fixed_start_day_1() -> None:
    from app.utils.date_utils import (
        CYCLE_MODE_FIXED_START_DAY,
        SettlementCycleRule,
        settlement_cycle_from_code,
        settlement_cycle_rule_label,
    )

    rule = SettlementCycleRule(CYCLE_MODE_FIXED_START_DAY, 1)
    label = settlement_cycle_rule_label(rule)
    _assert("0日" not in label and "1日至月底" in label, f"unexpected fixed start_day=1 label: {label}")
    info = settlement_cycle_from_code("2026-06期", rule)
    _assert(info.code == "2026-06期", f"expected 2026-06期, got {info.code}")
    _assert(info.start == date(2026, 6, 1), f"expected 2026-06-01, got {info.start}")
    _assert(info.end_inclusive == date(2026, 6, 30), f"expected 2026-06-30, got {info.end_inclusive}")


def _test_formula_and_aggregation_safety() -> None:
    from app.fields.aggregation_service import AggregationService
    from app.fields.formula_service import (
        FORMULA_APPROVAL_RATE,
        FORMULA_DAILY_APPROVAL_RATE,
        FORMULA_DAILY_QUALITY_VISIT_RATE,
        FORMULA_DAILY_SALES_CONVERSION_RATE,
        FORMULA_DAILY_SIGN_RATE,
        FORMULA_DAILY_WARRANT_CONVERSION_RATE,
        FORMULA_SIGN_RATE,
        FORMULA_WARRANT_CONVERSION_RATE,
        FormulaService,
        ratio_or_none,
    )

    fs = FormulaService()
    _assert(ratio_or_none(5, float("nan")) is None, "ratio_or_none must reject NaN")
    _assert(ratio_or_none(5, float("inf")) is None, "ratio_or_none must reject Inf")
    _assert(ratio_or_none(True, 2) is None, "ratio_or_none must reject bool")

    mixed_row = {
        "visit_count_daily": 2,
        "invalid_visit_count_daily": 1,
        "signing_count_daily": 1,
        "quality_visit_count_daily": 1,
        "approval_customer_count_daily": 1,
        "repayment_customer_count_daily": 1,
        "invitation_cumulative": 12,
        "signing_count_cumulative": 6,
        "quality_visit_count_cumulative": 5,
    }
    _assert_close(fs.calculate(FORMULA_DAILY_SIGN_RATE, mixed_row), 1.0, "daily_sign_rate")
    _assert_close(fs.calculate(FORMULA_DAILY_QUALITY_VISIT_RATE, mixed_row), 0.5, "daily_quality_visit_rate")
    _assert_close(fs.calculate(FORMULA_DAILY_APPROVAL_RATE, mixed_row), 1.0, "daily_approval_rate")
    _assert_close(fs.calculate(FORMULA_DAILY_SALES_CONVERSION_RATE, mixed_row), 0.5, "daily_sales_conversion_rate")
    _assert_close(fs.calculate(FORMULA_DAILY_WARRANT_CONVERSION_RATE, mixed_row), 1.0, "daily_warrant_conversion_rate")
    # Cumulative sign_rate must NOT subtract single-day invalid_visit_count_daily from invitation_cumulative
    _assert_close(fs.calculate(FORMULA_SIGN_RATE, mixed_row), 6.0 / 12.0, "cumulative sign_rate scope isolation")
    # Cumulative approval_rate / warrant_conversion_rate must NOT divide daily numerator by cumulative denominator
    _assert_close(fs.calculate(FORMULA_APPROVAL_RATE, mixed_row), 0.0, "cumulative approval_rate scope isolation")
    _assert_close(fs.calculate(FORMULA_WARRANT_CONVERSION_RATE, mixed_row), 0.0, "cumulative warrant scope isolation")

    agg = AggregationService(fs)
    _assert_close(agg.aggregate([1, float("nan"), float("inf"), True, False, 3], "sum"), 4.0, "agg filters nan/inf/bool")
    res = agg.aggregate_with_field_definitions(
        rows=[{"signing_count_daily": 2, "visit_count_daily": 4}],
        field_definitions=[
            {"field_key": "signing_count_daily", "aggregation": "sum"},
            {"field_key": "visit_count_daily", "aggregation": "sum"},
            {"field_key": "custom_rate", "aggregation": "formula", "formula_id": "daily_quality_visit_rate"},
        ],
        formula_map={"custom_rate": "daily_sales_conversion_rate"},
    )
    _assert_close(res["custom_rate"], 0.5, "caller formula_map override must win")


def _test_database_and_services(tmp_dir: Path) -> None:
    from app import APP_VERSION

    from app.db.database import DatabaseManager
    from app.fields.analysis_config_service import AnalysisConfigService
    from app.fields.config_pack_service import IMPORT_MODE_REPLACE
    from app.fields.display_config_service import DisplayFieldConfigService
    from app.fields.registry import PAGE_DATA_ENTRY, PAGE_PNG_TODAY, build_default_page_visibility_rows
    from app.services.import_service import ImportService

    db = DatabaseManager(str(tmp_dir / "regressions.db"))
    db.initialize()
    svc = _build_core_services(db)

    # 1. Auto-closing connection check
    with db.get_connection() as conn:
        conn.execute("SELECT 1").fetchone()
    try:
        conn.execute("SELECT 1")
        raise AssertionError("connection should be closed after with-block exit")
    except sqlite3.ProgrammingError:
        pass

    # 2. current_team_id preserved across db.initialize() restarts
    ok1, _m1, team1_id = svc["team_service"].save_team_config(
        None, "华东", "精英队", "王经理", "2026-06期", [{"account_manager_name": "张三", "target_amount": 100}]
    )
    ok2, _m2, team2_id = svc["team_service"].save_team_config(
        None, "华北", "精英队", "赵经理", "2026-06期", [{"account_manager_name": "李四", "target_amount": 200}]
    )
    _assert(ok1 and ok2 and team1_id and team2_id, "team creation failed")
    svc["team_service"].set_current_team_id(team2_id)
    db.initialize()
    _assert(svc["team_service"].get_current_team_id() == team2_id, "db.initialize() clobbered current_team_id")

    # 3. Team rename collision handled gracefully (no IntegrityError)
    ok_dup, msg_dup, dup_id = svc["team_service"].save_team_config(
        team2_id, "华东", "精英队", "王经理", "2026-06期", [{"account_manager_name": "李四", "target_amount": 200}]
    )
    _assert(not ok_dup and dup_id is None and "已存在" in msg_dup, f"expected friendly duplicate error, got {ok_dup}, {msg_dup}")

    # 4. upsert_import_member does not rename/crash on preferred_id collision
    members_t1 = svc["am_repo"].list_by_team(team1_id)
    am1_id = int(members_t1[0]["id"])
    am2_id = svc["am_repo"].ensure_member(team1_id, "李四", "2026-06-01T00:00:00")
    reused_id = svc["am_repo"].upsert_import_member(team1_id, am1_id, "李四", "2026-06-02T00:00:00")
    _assert(reused_id == am2_id, f"expected existing name row {am2_id}, got {reused_id}")
    _assert(svc["am_repo"].get_by_id(am1_id)["account_manager_name"] == "张三", "upsert_import_member renamed 张三")
    created_id = svc["am_repo"].upsert_import_member(team1_id, am1_id, "王五", "2026-06-02T00:00:00")
    _assert(created_id != am1_id and created_id > 0, "expected new member id for 王五")
    _assert(svc["am_repo"].get_by_id(am1_id)["account_manager_name"] == "张三", "张三 was modified on new name collision")

    # 5. Today Display daily rates (multi-day cycle)
    ok_d1, _, _ = svc["record_service"].save_team_day_sheet(
        team1_id,
        "2026-06-01",
        [
            {
                "account_manager_id": am1_id,
                "repayment_amount_daily": 40.0,
                "visit_count_daily": 10,
                "invalid_visit_count_daily": 0,
                "signing_count_daily": 5,
                "quality_visit_count_daily": 4,
                "approval_customer_count_daily": 2,
                "repayment_customer_count_daily": 1,
                "four_star_customer_count_daily": 2,
                "five_star_customer_count_daily": 1,
            }
        ],
    )
    ok_d2, _, _ = svc["record_service"].save_team_day_sheet(
        team1_id,
        "2026-06-02",
        [
            {
                "account_manager_id": am1_id,
                "repayment_amount_daily": 60.0,
                "visit_count_daily": 2,
                "invalid_visit_count_daily": 1,
                "signing_count_daily": 1,
                "quality_visit_count_daily": 1,
                "approval_customer_count_daily": 1,
                "repayment_customer_count_daily": 1,
                "four_star_customer_count_daily": 3,
                "five_star_customer_count_daily": 4,
            }
        ],
    )
    _assert(ok_d1 and ok_d2, "failed saving test daily records")
    preview = svc["record_service"].get_preview_rows(team1_id, "2026-06-02")
    p_row = next(r for r in preview if r["account_manager_id"] == am1_id)
    _assert_close(p_row["daily_signing_rate"], 1.0, "today daily_signing_rate")
    _assert_close(p_row["daily_quality_visit_rate"], 0.5, "today daily_quality_visit_rate")
    _assert_close(p_row["daily_approval_rate"], 1.0, "today daily_approval_rate")
    _assert_close(p_row["daily_sales_conversion_rate"], 0.5, "today daily_sales_conversion_rate")
    _assert_close(p_row["warrant_conversion_rate"], 1.0, "today daily warrant_conversion_rate")

    # 6. SummaryService multi-region same team name target aggregation
    am_t2_id = int(svc["am_repo"].list_by_team(team2_id)[0]["id"])
    svc["record_service"].save_team_day_sheet(
        team2_id,
        "2026-06-02",
        [{"account_manager_id": am_t2_id, "repayment_amount_daily": 50.0, "visit_count_daily": 1}],
    )
    by_team = svc["summary_service"].aggregate_records("2026-06-01", "2026-06-02", "团队")
    _assert(len(by_team) == 1, f"expected 1 merged team name row, got {len(by_team)}")
    _assert_close(by_team[0]["team_cycle_target"], 300.0, "multi-region same team name target sum")

    # 7. Export custom mode settlement_cycle_info uses start_date, not base_date
    ok_exp, _msg_exp, exp_path = svc["export_service"].export_json(
        team_id=team1_id,
        mode="自定义",
        base_date="2026-09-15",
        custom_start="2026-06-01",
        custom_end="2026-06-02",
        output_dir=str(tmp_dir / "exports"),
    )
    _assert(ok_exp and exp_path, "custom export failed")
    exp_payload = json.loads(Path(exp_path).read_text(encoding="utf-8"))
    _assert(exp_payload["settlement_cycle_info"]["cycle_code"] == "2026-06期", "export custom cycle_code wrong")
    _assert(exp_payload["settlement_cycle_info"]["cycle_start"] == "2026-06-01", "export custom cycle_start wrong")

    # 8. Legacy non-leap March bridge recognition
    hist = ImportService._extract_rule_history({"cycle_start": "2026-03-01", "cycle_end": "2026-03-28"})
    _assert(hist and hist[0]["rule_mode"] == "legacy_29", "non-leap March bridge not recognized as legacy_29")

    # 9. ExcelService stored cycle snapshot + logs int_cols
    raw_val = svc["excel_service"]._raw_value_for_field_def(
        {"field_key": "settlement_cycle_code"},
        {"record_date": "2026-07-30", "settlement_cycle_code": "2026-08期"},
    )
    _assert(raw_val == "2026-08期", f"excel should prefer stored cycle code, got {raw_val}")
    svc["import_log_repo"].insert(
        {
            "import_time": "2026-06-02T10:00:00",
            "file_name": "a.json",
            "file_path": "a.json",
            "export_id": "exp-1",
            "team_name": "精英队",
            "settlement_cycle_code": "2026-06期",
            "template_version": "2026.06",
            "result": "success",
            "message": "ok",
            "affected_record_count": 3,
        }
    )
    xlsx_path = tmp_dir / "company.xlsx"
    dataset = svc["summary_service"].build_company_dataset("2026-06-01", "2026-06-02")
    ok_xls, _ = svc["excel_service"].export_company_report(str(xlsx_path), "测试公司", "2026-06-01", "2026-06-02", dataset)
    _assert(ok_xls and xlsx_path.exists(), "excel export failed")
    import openpyxl

    wb = openpyxl.load_workbook(str(xlsx_path))
    ws_logs = wb["导入日志"]
    _assert(ws_logs.cell(row=3, column=11).number_format == "#,##0", "logs col 11 should be integer formatted")
    _assert(ws_logs.cell(row=3, column=9).number_format != "#,##0", "logs col 9 (result) must not be int formatted")
    wb.close()

    # 10. AdminDataService empty team_ids and hidden fixed-field edit
    _assert(svc["admin_data_service"].list_daily_records("2026-06-01", "2026-06-02", team_ids=[]) == [], "empty team_ids must return []")
    _assert(svc["admin_data_service"].list_account_manager_options(team_ids=[]) == [], "empty team_ids managers must return []")
    rec_d2 = svc["record_repo"].get_by_unique("2026-06-02", team1_id, am1_id)
    _assert(rec_d2 is not None, "missing test record")
    with db.get_connection() as conn:
        conn.execute(
            "UPDATE field_page_visibility SET visible = 0 WHERE page_key = ? AND field_key = 'four_star_customer_count_daily'",
            (PAGE_DATA_ENTRY,),
        )
        conn.commit()
    ok_edit, msg_edit, after_edit = svc["admin_data_service"].update_daily_record(
        int(rec_d2["id"]),
        {"four_star_customer_count_daily": 9},
        operator="admin",
    )
    _assert(ok_edit and after_edit and int(after_edit["four_star_customer_count_daily"]) == 9, f"admin hidden field edit failed: {msg_edit}")
    with db.get_connection() as conn:
        conn.execute(
            "UPDATE field_page_visibility SET visible = 1 WHERE page_key = ? AND field_key = 'four_star_customer_count_daily'",
            (PAGE_DATA_ENTRY,),
        )
        conn.commit()

    # 11. AuthService change_password with whitespace username
    ok_pwd, msg_pwd = svc["auth_service"].change_password(" admin ", "admin123", "newpass123")
    _assert(ok_pwd, f"change_password failed: {msg_pwd}")
    _assert(svc["auth_service"].login("admin", "newpass123"), "updated password should work for admin")

    # 12. LegacyMigrationService 4-star & 5-star preservation and hash consistency
    mig_file = tmp_dir / "legacy_stars.json"
    mig_file.write_text(
        json.dumps(
            {
                "export_info": {
                    "region": "华南",
                    "team_name": "迁移队",
                    "team_manager_name": "陈经理",
                    "start_date": "2026-06-05",
                    "end_date": "2026-06-05",
                },
                "records": [
                    {
                        "record_date": "2026-06-05",
                        "account_manager_name": "周六",
                        "repayment_amount_daily": 100.0,
                        "visit_count_daily": 3,
                        "four_star_customer_count_daily": 3,
                        "five_star_customer_count_daily": 4,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    prev_payload = svc["legacy_migration_service"].preview_legacy_file(str(mig_file))
    _assert(bool(prev_payload.get("ok")), f"legacy preview failed: {prev_payload}")
    ok_mig, msg_mig, _ = svc["legacy_migration_service"].apply_migration(prev_payload, operator="admin")
    _assert(ok_mig, f"legacy apply failed: {msg_mig}")
    mig_team = svc["team_repo"].find_by_identity("华南", "迁移队", "陈经理")
    mig_rows = svc["record_repo"].list_team_day_records(int(mig_team["id"]), "2026-06-05")
    _assert(len(mig_rows) == 1, "expected 1 migrated row")
    _assert(int(mig_rows[0]["four_star_customer_count_daily"]) == 3, "migrated 4-star count lost")
    _assert(int(mig_rows[0]["five_star_customer_count_daily"]) == 4, "migrated 5-star count lost")
    _assert(
        mig_rows[0]["record_hash"] == svc["record_service"].build_record_hash(mig_rows[0]),
        "migrated record_hash mismatch",
    )

    # 13. build_default_page_visibility_rows deduplication & restore_default_page_config("png_today")
    vis_rows = build_default_page_visibility_rows()
    vis_keys = [(r["field_key"], r["page_key"]) for r in vis_rows]
    _assert(len(vis_keys) == len(set(vis_keys)), "duplicate (field_key, page_key) in default page visibility rows")
    ok_rst, msg_rst = svc["field_admin_service"].restore_default_page_config(PAGE_PNG_TODAY, operator="admin")
    _assert(ok_rst, f"restore_default_page_config(png_today) failed: {msg_rst}")

    # 14. DisplayFieldConfigService template payload fallback for metric_field_keys & sections
    _assert(
        DisplayFieldConfigService._field_keys_from_template_payload({"metric_field_keys": ["a", "b"]}) == ["a", "b"],
        "metric_field_keys fallback broken",
    )
    _assert(
        DisplayFieldConfigService._field_keys_from_template_payload(
            {"sections": [{"field_keys": ["x", "y"]}, {"field_keys": ["y", "z"]}]}
        )
        == ["x", "y", "y", "z"],
        "sections fallback broken",
    )
    _assert(DisplayFieldConfigService._field_keys_from_template_payload(["not-a-dict"]) == [], "non-dict payload must return []")

    # 15. FieldAdminConfigService normalization, validation, BOM import, non-dict template rejection
    ok_bad_tpl, _ = svc["field_admin_service"].save_template_config("png_today_default", "[]", operator="admin")
    _assert(not ok_bad_tpl, "non-dict template json must be rejected")
    ok_nan, _ = svc["field_admin_service"].create_field(
        {
            "field_key": "bad_nan_field",
            "label": "非法默认值",
            "data_type": "amount",
            "category": "raw_daily",
            "default_value": "nan",
            "aggregation": "sum",
        },
        operator="admin",
    )
    _assert(not ok_nan, "NaN default_value must be rejected")
    ok_empty_label, _ = svc["field_admin_service"].create_field(
        {
            "field_key": "empty_label_field",
            "label": "",
            "data_type": "int",
            "category": "raw_daily",
            "default_value": "0",
            "aggregation": "sum",
        },
        operator="admin",
    )
    _assert(not ok_empty_label, "empty label must be rejected")
    ok_cf, _ = svc["field_admin_service"].create_field(
        {
            "field_key": "custom_formula_clear",
            "label": "自定义公式测试",
            "data_type": "percent",
            "category": "formula",
            "aggregation": "formula",
            "formula_id": "sign_rate",
        },
        operator="admin",
    )
    _assert(ok_cf, "custom formula field creation failed")
    ok_upd, msg_upd = svc["field_admin_service"].update_field(
        "custom_formula_clear",
        {
            "label": "自定义数字测试",
            "data_type": "amount",
            "category": "raw_daily",
            "aggregation": "sum",
            "formula_id": "",
        },
        operator="admin",
    )
    _assert(ok_upd, f"clearing formula_id on update failed: {msg_upd}")
    updated_f = svc["field_admin_service"].get_field("custom_formula_clear")
    _assert(updated_f["formula_id"] == "" and updated_f["storage_type"] == "dynamic_metric", "formula_id/storage_type not updated")

    # 16. FieldValueService NaN/Inf/bool, text "0", negative account_manager_id, atomic set_values
    fvs = svc["field_value_service"]
    _assert(not fvs.validate_value({"label": "a", "data_type": "amount"}, "nan")[0], "FVS must reject nan")
    _assert(not fvs.validate_value({"label": "a", "data_type": "amount"}, "inf")[0], "FVS must reject inf")
    _assert(not fvs.validate_value({"label": "a", "data_type": "int"}, True)[0], "FVS must reject bool")
    _assert(fvs.normalize_value({"label": "t", "data_type": "text"}, 0) == "0", "FVS must keep text '0'")
    _assert(fvs.get_value({"account_manager_id": -5}, "account_manager_id") == -5, "FVS must read negative legacy account_manager_id")
    try:
        fvs.set_values(int(rec_d2["id"]), {"custom_formula_clear": 12.5, "bad_nonexistent_field": 1})
        raise AssertionError("set_values should fail on unknown field")
    except KeyError:
        pass
    _assert(fvs.get_value({"id": int(rec_d2["id"])}, "custom_formula_clear") == 0.0, "set_values must rollback atomically")

    # 17. ConfigPackService version, BOM, dedup warnings, non-dict template, replace keeps system fields
    cps = svc["config_pack_service"]
    _assert(cps._compare_versions("1.1-win7", "1.1.2") < 0, "1.1-win7 must not parse as 1.1.7")
    _assert(cps._current_app_version() == APP_VERSION, "configuration packs must use the running version")
    pack_path = tmp_dir / "bom_pack.json"
    ok_cp, _ = cps.export_config_pack(str(pack_path), {"pack_id": "t1", "pack_version": "2026.06.01", "app_min_version": "2.2.0"})
    _assert(ok_cp, "config pack export failed")
    pack_path.write_text("\ufeff" + pack_path.read_text(encoding="utf-8"), encoding="utf-8")
    loaded_pack = cps.load_config_pack(str(pack_path))
    _assert("_load_error" not in loaded_pack, f"BOM config pack load failed: {loaded_pack.get('_load_error')}")
    val_res = cps.validate_config_pack(loaded_pack)
    _assert(not val_res.errors, f"2.2.0 pack should validate on v{APP_VERSION}: {val_res.errors}")

    # Non-dict template JSON must yield validation error, not AttributeError
    bad_tpl_pack = json.loads(json.dumps(loaded_pack))
    bad_tpl_pack["view_templates"][0]["config_json"] = "[]"
    bad_tpl_val = cps.validate_config_pack(bad_tpl_pack)
    _assert(bad_tpl_val.errors, "non-dict template json in pack must produce error")

    # Replace mode must not disable system_field=1 fields missing from a partial pack
    partial_pack = json.loads(json.dumps(loaded_pack))
    partial_pack["field_definitions"] = [r for r in partial_pack["field_definitions"] if r["field_key"] != "remark"]
    partial_pack["field_page_visibility"] = [r for r in partial_pack["field_page_visibility"] if r["field_key"] != "remark"]
    for tpl in partial_pack["view_templates"]:
        tpl_obj = json.loads(tpl["config_json"])
        if "field_keys" in tpl_obj:
            tpl_obj["field_keys"] = [k for k in tpl_obj["field_keys"] if k != "remark"]
        tpl["config_json"] = json.dumps(tpl_obj, ensure_ascii=False)
    partial_pack["checksum"] = cps.calculate_checksum(partial_pack)
    rep_res = cps.import_config_pack(partial_pack, mode=IMPORT_MODE_REPLACE, operator="admin")
    _assert(rep_res.success, f"replace import failed: {rep_res.errors}")
    remark_row = svc["field_admin_service"].get_field("remark")
    _assert(int(remark_row["enabled"]) == 1, "replace mode must not disable system_field=1")
    cps.restore_default_config(operator="admin")

    # 18. FieldConfigHealthService & AnalysisConfigService non-dict JSON resilience + no disabled resurrection
    with db.get_connection() as conn:
        conn.execute("UPDATE view_templates SET config_json = '[]' WHERE template_key IN ('png_today_default', 'analysis_default')")
        conn.execute("UPDATE field_definitions SET enabled = 0 WHERE field_key = 'four_star_customer_count_daily'")
        conn.execute("DELETE FROM field_page_visibility WHERE page_key = 'analysis' AND field_key = 'four_star_customer_count_daily'")
        conn.commit()
    health = svc["field_admin_service"].get_config_health()
    _assert(int(health["summary"]["error_count"]) > 0, "health check should report non-dict PNG template without crashing")
    acs = AnalysisConfigService(db)
    analysis_keys = {r["field_key"] for r in acs.get_analysis_fields()}
    _assert("four_star_customer_count_daily" not in analysis_keys, "disabled analysis field must not be resurrected")
    cps.restore_default_config(operator="admin")

    # 19. TemplateService validation & atomicity
    ok_tbad, _ = svc["template_service"].create_template(
        "坏模板", "v_bad", fields=[{"field_key": "a", "field_label": "A", "field_type": "invalid"}], make_active=True
    )
    _assert(not ok_tbad, "invalid template field type must be rejected")
    ok_tmiss, _ = svc["template_service"].update_template_fields(999999, [{"field_key": "a", "field_label": "A", "field_type": "text"}])
    _assert(not ok_tmiss, "updating non-existent template must fail gracefully")

    # 20. lock_active_rule with future scheduled rule + get_preview_rows rule_key isolation
    db2 = DatabaseManager(str(tmp_dir / "cycle_lock.db"))
    db2.initialize()
    svc2 = _build_core_services(db2)
    ok_sched, msg_sched, _ = svc2["cycle_service"].schedule_successor_rule("fixed_start_day", 10, "2099-08-10", "admin")
    _assert(ok_sched, f"schedule future rule failed: {msg_sched}")
    ok_lock, msg_lock, st_lock = svc2["cycle_service"].lock_active_rule("admin")
    _assert(ok_lock and st_lock["is_locked"], f"lock_active_rule failed to lock current rule when future rule exists: {msg_lock}, {st_lock}")

    # Test get_preview_rows rule_key target isolation across 2026-07-31 (legacy_29) vs 2026-08-01 (calendar_month)
    db3 = DatabaseManager(str(tmp_dir / "cycle_preview_target.db"))
    db3.initialize()
    with db3.get_connection() as conn:
        conn.execute("DELETE FROM settlement_cycle_rules")
        conn.execute(
            """
            INSERT INTO settlement_cycle_rules
            (rule_key, rule_mode, start_day, effective_from, is_active, is_locked, created_at, updated_at, created_by, updated_by)
            VALUES ('legacy_29', 'legacy_29', 29, '1900-01-01', 1, 1, '2026-01-01T00:00:00', '2026-01-01T00:00:00', 'sys', 'sys')
            """
        )
        conn.commit()
    svc3 = _build_core_services(db3)
    ok_s3, _, _ = svc3["cycle_service"].schedule_successor_rule("calendar_month", 1, "2026-08-01", "admin")
    _assert(ok_s3, "failed scheduling 2026-08-01 calendar_month")
    ok_t3, _, t3_id = svc3["team_service"].save_team_config(
        None, "华东", "隔离队", "李经理", "2026-08期", [{"account_manager_name": "甲", "target_amount": 0}]
    )
    _assert(ok_t3 and t3_id, "team creation failed")
    am3_id = int(svc3["am_repo"].list_by_team(t3_id)[0]["id"])
    rk_legacy = svc3["cycle_service"].rule_key_for_date(date(2026, 7, 31))
    rk_cal = svc3["cycle_service"].rule_key_for_date(date(2026, 8, 1))
    svc3["target_repo"].upsert_target(t3_id, am3_id, "2026-08期", 100.0, "2026-07-29T00:00:00", settlement_cycle_rule_key=rk_legacy)
    svc3["target_repo"].upsert_target(t3_id, am3_id, "2026-08期", 250.0, "2026-08-01T00:00:00", settlement_cycle_rule_key=rk_cal)
    p_legacy = svc3["record_service"].get_preview_rows(t3_id, "2026-07-31")
    p_cal = svc3["record_service"].get_preview_rows(t3_id, "2026-08-01")
    _assert_close(p_legacy[0]["cycle_target"], 100.0, "preview target on 2026-07-31 must use legacy_29 rule_key")
    _assert_close(p_cal[0]["cycle_target"], 250.0, "preview target on 2026-08-01 must use calendar_month rule_key")


def _test_business_logic_improvements(tmp_dir: Path) -> None:
    from app.db.database import DatabaseManager
    from app.fields.analysis_config_service import AnalysisConfigService
    from app.services.star_customer_alert_service import StarCustomerAlertService
    from app.services.target_progress_service import TargetProgressService

    db = DatabaseManager(str(tmp_dir / "logic_improvements.db"))
    db.initialize()
    svc = _build_core_services(db)

    # 1. daily_warrant_conversion_rate registered and populated on Today Display + query summary cumulative aliases
    today_keys = [r["field_key"] for r in svc["record_service"].get_today_display_field_definitions()]
    _assert("daily_warrant_conversion_rate" in today_keys, "today display should include daily_warrant_conversion_rate")
    ok_t, _, tid = svc["team_service"].save_team_config(
        None, "华东", "逻辑测试队", "张经理", "2026-06期",
        [{"account_manager_name": "老员工", "target_amount": 0}, {"account_manager_name": "新员工", "target_amount": 0}],
    )
    _assert(ok_t and tid, "team setup failed")
    members = {m["account_manager_name"]: int(m["id"]) for m in svc["am_repo"].list_by_team(tid)}
    old_id = members["老员工"]
    new_id = members["新员工"]

    svc["record_service"].save_team_day_sheet(
        tid,
        "2026-06-01",
        [{"account_manager_id": old_id, "visit_count_daily": 4, "signing_count_daily": 2, "repayment_customer_count_daily": 1, "four_star_customer_count_daily": 0, "five_star_customer_count_daily": 0}],
    )
    preview = svc["record_service"].get_preview_rows(tid, "2026-06-01")
    old_prev = next(r for r in preview if r["account_manager_id"] == old_id)
    _assert_close(old_prev["daily_warrant_conversion_rate"], 0.5, "daily_warrant_conversion_rate mismatch")
    _assert_close(old_prev["warrant_conversion_rate"], 0.5, "compat warrant_conversion_rate mismatch")
    qs = svc["record_service"].get_query_summary_grouped_by_account_manager(
        mode="自定义", base_date="2026-06-01", team_id=None, team_ids=[tid], custom_start="2026-06-01", custom_end="2026-06-01"
    )
    qs_old = next(r for r in qs["rows"] if r["account_manager_id"] == old_id)
    _assert(qs_old["visit_count_cumulative"] == 4 and qs_old["repayment_customer_count_cumulative"] == 1, "query cumulative aliases missing")

    # 3. AnalysisConfigService exposes loan_amount, repayment_customer_count, target_progress + custom formula
    acs = AnalysisConfigService(db)
    ranking_keys = {k for _label, k in acs.get_metric_options("ranking")}
    _assert({"loan_amount", "repayment_customer_count", "target_progress"}.issubset(ranking_keys), f"missing ranking keys: {ranking_keys}")
    ok_cf, msg_cf = svc["field_admin_service"].create_field(
        {
            "field_key": "custom_conv_rate",
            "label": "自定义转化率",
            "data_type": "percent",
            "category": "formula",
            "aggregation": "formula",
            "formula_id": "sales_conversion_rate",
        },
        operator="admin",
    )
    _assert(ok_cf, f"create custom formula failed: {msg_cf}")
    svc["field_admin_service"].save_field_visibility("custom_conv_rate", {"analysis": 1}, operator="admin")
    conv_keys = {k for _label, k in acs.get_metric_options("conversion")}
    _assert("custom_conv_rate" in conv_keys, "custom formula field missing from conversion options")

    # 4. TargetProgressService workday time progress + cycle mid-period evaluation + not_started
    tps = TargetProgressService()
    # 2026-06-01 (Mon) ~ 2026-06-07 (Sun): 5 workdays. On Fri 06-05 -> 5/5 = 1.0! On Mon 06-01 -> 1/5 = 0.2!
    _assert_close(tps.calc_time_progress("2026-06-01", "2026-06-07", "2026-06-01"), 0.2, "Mon workday progress should be 20%")
    _assert_close(tps.calc_time_progress("2026-06-01", "2026-06-07", "2026-06-05"), 1.0, "Fri workday progress should be 100%")
    # Mid-month cycle check: 2026-06-01~2026-06-30 has 22 workdays; on 2026-06-03 (3rd workday = 3/22 ≈ 13.6%), 15% actual -> ok/excellent, NOT lagging!
    mid_cycle = tps.calc_cycle_target_status(150.0, 1000.0, "2026-06-01", "2026-06-30", "2026-06-03")
    _assert(mid_cycle["status_code"] in {"ok", "excellent"}, f"mid-cycle should not be lagging: {mid_cycle}")
    not_started = tps.calc_cycle_target_status(0.0, 1000.0, "2099-06-01", "2099-06-30", "2026-06-03")
    _assert(not_started["status_code"] == "not_started", f"future cycle should be not_started: {not_started}")

    # 5. StarCustomerAlertService skips team holidays, new-hire pre-entry days, and uses latest status on recovery
    star_svc = StarCustomerAlertService(svc["record_repo"], svc["am_repo"], svc["team_repo"])
    # New hire has no records yet -> must NOT alert
    st_new = star_svc.get_star_alert_status_for_date(tid, new_id, "2026-06-03")
    _assert(not st_new["four_star_alert"], "new hire without records must not trigger star alert")
    # Old employee low on Mon 06-01, Tue 06-02; Wed 06-03 is team-wide holiday (0 records for team); Thu 06-04 low -> 3 effective team workdays low -> alert!
    svc["record_service"].save_team_day_sheet(
        tid, "2026-06-02", [{"account_manager_id": old_id, "four_star_customer_count_daily": 1, "five_star_customer_count_daily": 1}]
    )
    st_before_3 = star_svc.get_star_alert_status_for_date(tid, old_id, "2026-06-03")
    _assert(not st_before_3["four_star_alert"], "team holiday (06-03) should not count as 3rd low workday")
    svc["record_service"].save_team_day_sheet(
        tid, "2026-06-04", [{"account_manager_id": old_id, "four_star_customer_count_daily": 0, "five_star_customer_count_daily": 0}]
    )
    st_on_3 = star_svc.get_star_alert_status_for_date(tid, old_id, "2026-06-04")
    _assert(st_on_3["four_star_alert"], "3 consecutive active team workdays below threshold must alert")
    # Recovery on Fri 06-05 -> range query should clear current alert while keeping history dates
    svc["record_service"].save_team_day_sheet(
        tid, "2026-06-05", [{"account_manager_id": old_id, "four_star_customer_count_daily": 3, "five_star_customer_count_daily": 3}]
    )
    st_range = star_svc.get_star_alert_status_for_range(tid, old_id, "2026-06-01", "2026-06-05")
    _assert(not st_range["four_star_alert"], "recovered manager should not stay alerted at range end")
    _assert("2026-06-04" in st_range["four_star_alert_dates"], "historical alert date should remain recorded")

    # 6. FieldAdminConfigService blocks incompatible data_type change when historical values exist
    ok_txt, _ = svc["field_admin_service"].create_field(
        {
            "field_key": "custom_note_metric",
            "label": "自定义备注指标",
            "data_type": "text",
            "category": "raw_daily",
            "aggregation": "latest",
        },
        operator="admin",
    )
    _assert(ok_txt, "create custom text metric failed")
    rec_row = svc["record_repo"].get_by_unique("2026-06-01", tid, old_id)
    svc["field_value_service"].set_value(int(rec_row["id"]), "custom_note_metric", "重点跟进")
    ok_bad_chg, msg_bad_chg = svc["field_admin_service"].update_field(
        "custom_note_metric",
        {"label": "自定义备注指标", "data_type": "int", "category": "raw_daily", "aggregation": "sum"},
        operator="admin",
    )
    _assert(not ok_bad_chg and "历史数据" in msg_bad_chg, f"expected incompatible type block, got {ok_bad_chg}, {msg_bad_chg}")
    # Compatible text -> textarea change still allowed
    ok_good_chg, msg_good_chg = svc["field_admin_service"].update_field(
        "custom_note_metric",
        {"label": "自定义备注指标", "data_type": "textarea", "category": "raw_daily", "aggregation": "latest"},
        operator="admin",
    )
    _assert(ok_good_chg, f"compatible text->textarea should succeed: {msg_good_chg}")


def main() -> int:
    _test_date_utils_fixed_start_day_1()
    _test_formula_and_aggregation_safety()
    tmp_dir = Path(tempfile.mkdtemp(prefix="daybyday_bugfix_regressions_"))
    try:
        _test_database_and_services(tmp_dir)
        _test_business_logic_improvements(tmp_dir)
    finally:
        shutil.rmtree(str(tmp_dir), ignore_errors=True)
    print("[bugfix_regressions] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
