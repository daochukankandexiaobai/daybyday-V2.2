from __future__ import annotations

from app.config.field_compat import default_template_fields
from app.db.repositories import TemplateRepository
from app.utils.date_utils import now_iso


DEFAULT_FIELDS = default_template_fields(include_future=False)


class TemplateService:
    def __init__(self, template_repo: TemplateRepository, settings_service) -> None:
        self.template_repo = template_repo
        self.settings_service = settings_service

    def list_templates(self) -> list[dict]:
        return self.template_repo.list_templates()

    def get_active_template(self) -> dict | None:
        return self.template_repo.get_active_template()

    def get_active_template_version(self) -> str:
        active = self.get_active_template()
        if active:
            return active["template_version"]
        return self.settings_service.get("template_version", "")

    def get_fields(self, template_id: int) -> list[dict]:
        return self.template_repo.get_fields(template_id)

    @staticmethod
    def _validate_fields(fields: list[dict]) -> tuple[bool, str, list[dict]]:
        normalized: list[dict] = []
        seen_keys: set[str] = set()
        for idx, item in enumerate(fields, start=1):
            if not isinstance(item, dict):
                return False, "第{}项字段格式错误".format(idx), []
            field_key = str(item.get("field_key", "") or "").strip()
            field_label = str(item.get("field_label", "") or "").strip()
            field_type = str(item.get("field_type", "") or "").strip()
            if not field_key or not field_label:
                return False, "字段 key/label 不能为空", []
            if field_key in seen_keys:
                return False, "字段 key 重复: {}".format(field_key), []
            if field_type not in {"text", "int", "date", "textarea"}:
                return False, "字段类型仅支持 text/int/date/textarea", []
            try:
                is_required = 1 if int(item.get("is_required", 0) or 0) else 0
                display_order = int(item.get("display_order", idx) if item.get("display_order") is not None else idx)
            except (TypeError, ValueError):
                return False, "字段 {} 的 is_required/display_order 必须为整数".format(field_key), []
            seen_keys.add(field_key)
            normalized.append(
                {
                    "field_key": field_key,
                    "field_label": field_label,
                    "field_type": field_type,
                    "is_required": is_required,
                    "display_order": display_order,
                }
            )
        return True, "", normalized

    def create_template(
        self,
        template_name: str,
        template_version: str,
        fields: list[dict] | None = None,
        make_active: bool = False,
    ) -> tuple[bool, str]:
        clean_name = str(template_name or "").strip()
        clean_version = str(template_version or "").strip()
        if not clean_name or not clean_version:
            return False, "模板名称和版本号不能为空"

        target_fields = DEFAULT_FIELDS if fields is None else fields
        ok, err, normalized_fields = self._validate_fields(target_fields)
        if not ok:
            return False, err

        if self.template_repo.get_by_version(clean_version):
            return False, "模板版本已存在"

        now = now_iso()
        with self.template_repo.db.transaction() as conn:
            if make_active:
                conn.execute("UPDATE templates SET is_active = 0")
            cursor = conn.execute(
                """
                INSERT INTO templates (template_name, template_version, is_active, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (clean_name, clean_version, 1 if make_active else 0, now),
            )
            template_id = int(cursor.lastrowid)
            for field in normalized_fields:
                conn.execute(
                    """
                    INSERT INTO template_fields
                    (template_id, field_key, field_label, field_type, is_required, display_order)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        template_id,
                        field["field_key"],
                        field["field_label"],
                        field["field_type"],
                        field["is_required"],
                        field["display_order"],
                    ),
                )
            if make_active:
                conn.execute(
                    "INSERT INTO app_settings (key, value) VALUES ('template_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (clean_version,),
                )
                conn.execute(
                    "INSERT INTO app_settings (key, value) VALUES ('current_template_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (clean_version,),
                )

        return True, "模板创建成功"

    def set_active_template(self, template_id: int) -> tuple[bool, str]:
        templates = self.template_repo.list_templates()
        target = next((x for x in templates if x["id"] == template_id), None)
        if target is None:
            return False, "模板不存在"

        self.template_repo.set_active(template_id)
        self.settings_service.set_template_version(target["template_version"])
        return True, "已切换当前模板"

    def update_template_fields(self, template_id: int, fields: list[dict]) -> tuple[bool, str]:
        templates = self.template_repo.list_templates()
        if not any(int(x.get("id", 0) or 0) == int(template_id) for x in templates):
            return False, "模板不存在"
        ok, err, normalized_fields = self._validate_fields(fields)
        if not ok:
            return False, err

        self.template_repo.replace_fields(template_id, normalized_fields)
        return True, "字段已保存"
