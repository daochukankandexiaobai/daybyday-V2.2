from __future__ import annotations

from collections import defaultdict

from app.db.repositories import SettlementCycleRuleRepository
from app.services.settlement_cycle_service import SettlementCycleService
from app.utils.date_utils import (
    day_end_iso,
    day_start_iso,
    parse_date,
)
from app.utils.metrics_utils import aggregate_daily_rows


class SummaryService:
    """V1.0 公司汇总服务。"""

    def __init__(
        self,
        record_repo,
        import_log_repo,
        cycle_target_repo,
        target_alert_service=None,
        star_customer_alert_service=None,
        settlement_cycle_service=None,
    ) -> None:
        self.record_repo = record_repo
        self.import_log_repo = import_log_repo
        self.cycle_target_repo = cycle_target_repo
        self.target_alert_service = target_alert_service
        self.star_customer_alert_service = star_customer_alert_service
        self.settlement_cycle_service = settlement_cycle_service or SettlementCycleService(
            SettlementCycleRuleRepository(record_repo.db)
        )

    def _aggregate_rows(self, rows: list[dict], target: float = 0.0, include_progress: bool = True) -> dict:
        return aggregate_daily_rows(rows, team_target=target, include_progress=include_progress)

    def aggregate_records(self, start_date: str, end_date: str, group_by: str) -> list[dict]:
        rows = self.record_repo.list_all_records(start_date, end_date)
        if not rows:
            return []

        crosses = self.settlement_cycle_service.range_crosses_cycles(parse_date(start_date), parse_date(end_date))
        include_progress = not crosses
        cycle_code = self.settlement_cycle_service.cycle_for_date(parse_date(start_date)).code if not crosses else ""
        cycle_rule_key = self.settlement_cycle_service.rule_key_for_date(parse_date(start_date)) if not crosses else ""

        key_func_map = {
            "全公司": lambda x: "全公司",
            "区域": lambda x: x.get("region", ""),
            "团队": lambda x: x.get("team_name_snapshot", ""),
            "客户经理": lambda x: x.get("account_manager_name_snapshot", ""),
        }
        key_func = key_func_map.get(group_by, key_func_map["全公司"])

        buckets: dict[str, list[dict]] = defaultdict(list)
        team_ids_map: dict[str, set[int]] = defaultdict(set)
        for row in rows:
            key = key_func(row) or "未分组"
            buckets[key].append(row)
            if group_by == "团队":
                tid = int(row.get("team_id", 0) or 0)
                if tid > 0:
                    team_ids_map[key].add(tid)

        result: list[dict] = []
        for key, bucket in sorted(buckets.items(), key=lambda x: x[0]):
            target = 0.0
            if include_progress and group_by == "团队":
                for team_id in sorted(team_ids_map.get(key, set())):
                    target += self.cycle_target_repo.team_target_sum(team_id, cycle_code, cycle_rule_key)
            agg = self._aggregate_rows(bucket, target=target, include_progress=include_progress)
            result.append({"group_name": key, "cross_cycle": crosses, **agg})

        return result

    def build_company_dataset(self, start_date: str, end_date: str) -> dict:
        rows = self.record_repo.list_all_records(start_date, end_date)
        by_account_manager = self.aggregate_records(start_date, end_date, "客户经理")
        by_team = self.aggregate_records(start_date, end_date, "团队")
        total = self.aggregate_records(start_date, end_date, "全公司")

        crosses = self.settlement_cycle_service.range_crosses_cycles(parse_date(start_date), parse_date(end_date))
        cycle_targets: list[dict] = []
        if not crosses:
            start_obj = parse_date(start_date)
            cycle_code = self.settlement_cycle_service.cycle_for_date(start_obj).code
            cycle_rule_key = self.settlement_cycle_service.rule_key_for_date(start_obj)
            team_ids = sorted({int(x.get("team_id", 0) or 0) for x in rows if int(x.get("team_id", 0) or 0) > 0})
            for team_id in team_ids:
                cycle_targets.extend(self.cycle_target_repo.list_targets(team_id, cycle_code, cycle_rule_key))

        start_time = day_start_iso(parse_date(start_date))
        end_time = day_end_iso(parse_date(end_date))
        logs = self.import_log_repo.list_logs(start_time=start_time, end_time=end_time, result="")

        return {
            "raw_records": rows,
            "by_account_manager": by_account_manager,
            "by_team": by_team,
            "total_summary": total,
            "cycle_targets": cycle_targets,
            "alert_rows": self._build_alert_rows(start_date, end_date, rows, crosses),
            "import_logs": logs,
            "cross_cycle": crosses,
        }

    def _build_alert_rows(self, start_date: str, end_date: str, rows: list[dict], crosses: bool) -> list[dict]:
        if self.target_alert_service is None or self.star_customer_alert_service is None:
            return []
        bundle = self.target_alert_service.build_alert_bundle_for_rows(
            rows=rows,
            start_date=start_date,
            end_date=end_date,
            cross_cycle=crosses,
            star_customer_alert_service=self.star_customer_alert_service,
        )
        return list(bundle.get("alert_extensions", []))
