from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from app.config.field_profiles import PNG_SECTION_PROFILES, PROFILE_PREVIEW_TABLE, get_profile_field_keys
from app.db.database import DatabaseManager
from app.fields.registry import PAGE_PNG_TODAY
from app.utils.qt_compat import QRect, Qt
from app.utils.qt_compat import QColor, QFont, QFontMetrics, QImage, QPainter, QPen

from app.utils.file_utils import ensure_dir, sanitize_component
from app.utils.log_utils import get_logger
from app.utils.paths import brand_logo_path


@dataclass(frozen=True)
class ImageSectionSpec:
    index: int
    title: str
    file_suffix: str
    column_indexes: tuple[int, ...]


_PREVIEW_FIELD_KEYS = get_profile_field_keys(PROFILE_PREVIEW_TABLE)
_PREVIEW_FIELD_INDEXES = {field_key: idx for idx, field_key in enumerate(_PREVIEW_FIELD_KEYS)}


def _build_image_section_specs() -> tuple[ImageSectionSpec, ...]:
    specs: list[ImageSectionSpec] = []
    for profile in PNG_SECTION_PROFILES:
        column_indexes = tuple(
            _PREVIEW_FIELD_INDEXES[field_key]
            for field_key in profile.field_keys
            if field_key in _PREVIEW_FIELD_INDEXES
        )
        specs.append(
            ImageSectionSpec(
                index=profile.index,
                title=profile.title,
                file_suffix=profile.file_suffix,
                column_indexes=column_indexes,
            )
        )
    return tuple(specs)


def _ensure_identity_fields(field_keys: list[str]) -> list[str]:
    result: list[str] = []
    for key in ["record_date", "account_manager_name"]:
        if key not in field_keys:
            result.append(key)
    for key in field_keys:
        if key not in result:
            result.append(key)
    return result


def _safe_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


class ReportImageService:
    """今日展示图片导出服务：4张分图 + 1张纵向总图。"""

    SECTION_SPECS: tuple[ImageSectionSpec, ...] = _build_image_section_specs()

    def __init__(self, db_manager=None) -> None:
        self.logger = get_logger("report_image_service")
        self.db_manager = db_manager
        self.logo_image = self._load_logo()

    def _load_logo(self) -> QImage | None:
        logo_path = brand_logo_path()
        if not logo_path.exists():
            self.logger.warning("Logo 文件不存在: %s", logo_path)
            return None

        image = QImage(str(logo_path))
        if image.isNull():
            self.logger.warning("Logo 文件读取失败: %s", logo_path)
            return None
        return image

    def _scaled_logo(self, size: int) -> QImage | None:
        if self.logo_image is None:
            return None
        return self.logo_image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def export_today_preview_bundle(
        self,
        *,
        output_dir: str | Path,
        record_date: str,
        settlement_cycle_code: str,
        region: str,
        team_name: str,
        team_manager_name: str,
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        field_keys: Sequence[str] | None = None,
        cell_styles: Sequence[Sequence[dict]] | None = None,
        alert_summary: Sequence[str] | None = None,
    ) -> dict[str, str | list[str]]:
        """导出分图和总图，返回全部输出路径。"""
        out_dir = ensure_dir(str(output_dir))
        prefix = self._build_prefix(record_date, settlement_cycle_code)
        info_line = self._build_info_line(record_date, settlement_cycle_code, region, team_name, team_manager_name)

        part_paths: list[str] = []
        part_images: list[QImage] = []
        for spec in self._resolve_today_section_specs(field_keys):
            section_headers, section_rows, section_styles = self._slice_rows(
                headers,
                rows,
                spec.column_indexes,
                cell_styles=cell_styles,
            )
            image = self._render_table_image(
                title=spec.title,
                info_line=info_line,
                alert_summary=alert_summary or [],
                headers=section_headers,
                rows=section_rows,
                cell_styles=section_styles,
            )
            safe_suffix = sanitize_component(spec.file_suffix) or "分图"
            file_name = f"{prefix}_{spec.index:02d}_{safe_suffix}.png"
            file_path = out_dir / file_name
            if not image.save(str(file_path), "PNG"):
                raise RuntimeError(f"分图保存失败: {file_path}")
            part_paths.append(str(file_path))
            part_images.append(image)

        total_image = self._compose_total_image(
            title="今日展示汇总图",
            info_line=info_line,
            alert_summary=alert_summary or [],
            part_images=part_images,
        )
        total_path = out_dir / f"{prefix}_总图.png"
        if not total_image.save(str(total_path), "PNG"):
            raise RuntimeError(f"总图保存失败: {total_path}")

        self.logger.info(
            "今日展示图片导出成功 dir=%s total=%s parts=%s",
            out_dir,
            total_path,
            ",".join(part_paths),
        )
        return {
            "output_dir": str(out_dir),
            "total_path": str(total_path),
            "part_paths": part_paths,
        }

    def _resolve_today_section_specs(self, field_keys: Sequence[str] | None = None) -> tuple[ImageSectionSpec, ...]:
        source_field_keys = tuple(field_keys or _PREVIEW_FIELD_KEYS)
        field_indexes = {str(field_key): idx for idx, field_key in enumerate(source_field_keys)}
        template_sections = self._load_png_template_sections()
        if template_sections:
            specs = self._section_specs_from_template(template_sections, field_indexes)
            if specs:
                return specs
            self.logger.warning("PNG模板未生成有效分图，使用默认PNG模板")
        return self._default_section_specs(field_indexes)

    def _load_png_template_sections(self) -> list[dict]:
        db_manager = self.db_manager
        if db_manager is None:
            try:
                db_manager = DatabaseManager()
            except Exception:  # noqa: BLE001
                return []

        try:
            with db_manager.get_connection() as conn:
                row = conn.execute(
                    """
                    SELECT config_json
                    FROM view_templates
                    WHERE template_key = ?
                      AND page_key = ?
                      AND enabled = 1
                    ORDER BY is_default DESC, id ASC
                    LIMIT 1
                    """,
                    ("png_today_default", PAGE_PNG_TODAY),
                ).fetchone()
                if row is None:
                    return []
                payload = json.loads(str(row["config_json"] or "{}"))
                sections = payload.get("sections", [])
                if not isinstance(sections, list):
                    return []
                return [section for section in sections if isinstance(section, dict)]
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("读取PNG字段模板失败，使用默认模板: %s", exc)
            return []

    def _section_specs_from_template(
        self,
        sections: Sequence[dict],
        field_indexes: dict[str, int],
    ) -> tuple[ImageSectionSpec, ...]:
        specs: list[ImageSectionSpec] = []
        for fallback_index, section in enumerate(sections, start=1):
            raw_field_keys = section.get("field_keys", [])
            if not isinstance(raw_field_keys, list):
                continue
            field_keys = _ensure_identity_fields([str(item) for item in raw_field_keys if str(item).strip()])
            missing_keys = [key for key in field_keys if key not in field_indexes]
            for field_key in missing_keys:
                self.logger.warning(
                    "PNG模板字段不存在或当前页面未显示，已跳过 section=%s field=%s",
                    section.get("key") or section.get("title") or fallback_index,
                    field_key,
                )
            column_indexes = tuple(field_indexes[key] for key in field_keys if key in field_indexes)
            if not column_indexes:
                self.logger.warning(
                    "PNG模板分图无有效字段，已跳过 section=%s",
                    section.get("key") or section.get("title") or fallback_index,
                )
                continue
            specs.append(
                ImageSectionSpec(
                    index=_safe_int(section.get("index"), fallback_index),
                    title=str(section.get("title") or "今日展示分图"),
                    file_suffix=str(section.get("file_suffix") or section.get("key") or "分图"),
                    column_indexes=column_indexes,
                )
            )
        return tuple(sorted(specs, key=lambda item: item.index))

    @staticmethod
    def _default_section_specs(field_indexes: dict[str, int]) -> tuple[ImageSectionSpec, ...]:
        specs: list[ImageSectionSpec] = []
        for profile in PNG_SECTION_PROFILES:
            field_keys = _ensure_identity_fields(list(profile.field_keys))
            column_indexes = tuple(
                field_indexes[field_key]
                for field_key in field_keys
                if field_key in field_indexes
            )
            if not column_indexes:
                continue
            specs.append(
                ImageSectionSpec(
                    index=profile.index,
                    title=profile.title,
                    file_suffix=profile.file_suffix,
                    column_indexes=column_indexes,
                )
            )
        return tuple(specs)

    def export_query_summary_bundle(
        self,
        *,
        output_dir: str | Path,
        title: str,
        mode: str,
        start_date: str,
        end_date: str,
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        cell_styles: Sequence[Sequence[dict]] | None = None,
        alert_summary: Sequence[str] | None = None,
    ) -> dict[str, str | list[str]]:
        out_dir = ensure_dir(str(output_dir))
        safe_start = sanitize_component(start_date or "未知开始")
        safe_end = sanitize_component(end_date or "未知结束")
        prefix = f"查询汇总_{sanitize_component(mode or '查询')}_{safe_start}_{safe_end}"
        info_line = f"模式：{mode or '-'}  |  查询范围：{start_date or '-'} ~ {end_date or '-'}"

        image = self._render_table_image(
            title=title or "查询汇总",
            info_line=info_line,
            alert_summary=alert_summary or [],
            headers=headers,
            rows=rows,
            cell_styles=cell_styles,
        )
        part_path = out_dir / f"{prefix}_01_汇总表.png"
        if not image.save(str(part_path), "PNG"):
            raise RuntimeError(f"查询汇总分图保存失败: {part_path}")

        total_image = self._compose_total_image(
            title=title or "查询汇总总图",
            info_line=info_line,
            alert_summary=alert_summary or [],
            part_images=[image],
        )
        total_path = out_dir / f"{prefix}_总图.png"
        if not total_image.save(str(total_path), "PNG"):
            raise RuntimeError(f"查询汇总总图保存失败: {total_path}")

        return {
            "output_dir": str(out_dir),
            "total_path": str(total_path),
            "part_paths": [str(part_path)],
        }

    @staticmethod
    def _slice_rows(
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        column_indexes: tuple[int, ...],
        cell_styles: Sequence[Sequence[dict]] | None = None,
    ) -> tuple[list[str], list[list[str]], list[list[dict]] | None]:
        section_headers = [str(headers[idx]) if idx < len(headers) else "" for idx in column_indexes]
        section_rows: list[list[str]] = []
        section_styles: list[list[dict]] = []
        for row_idx, row in enumerate(rows):
            section_rows.append([str(row[idx]) if idx < len(row) else "" for idx in column_indexes])
            if cell_styles is not None:
                source_style_row = cell_styles[row_idx] if row_idx < len(cell_styles) else []
                section_styles.append(
                    [
                        dict(source_style_row[idx]) if idx < len(source_style_row) and isinstance(source_style_row[idx], dict) else {}
                        for idx in column_indexes
                    ]
                )
        return section_headers, section_rows, section_styles if cell_styles is not None else None

    @staticmethod
    def _build_prefix(record_date: str, settlement_cycle_code: str) -> str:
        safe_cycle = sanitize_component(settlement_cycle_code or "未知周期")
        safe_date = sanitize_component(record_date or "未知日期")
        return f"今日展示_{safe_cycle}_{safe_date}"

    @staticmethod
    def _build_info_line(
        record_date: str,
        settlement_cycle_code: str,
        region: str,
        team_name: str,
        team_manager_name: str,
    ) -> str:
        date_part = f"日期：{record_date or '-'}"
        cycle_part = f"结算周期：{settlement_cycle_code or '-'}"
        team_part = f"团队：{team_name or '-'}"
        manager_part = f"团队经理：{team_manager_name or '-'}"
        region_part = f"区域：{region or '-'}"
        return "  |  ".join([date_part, cycle_part, region_part, team_part, manager_part])

    @staticmethod
    def _is_numeric_text(text: str) -> bool:
        return bool(re.fullmatch(r"-?\d+(\.\d+)?%?", text.strip()))

    @staticmethod
    def _is_summary_row(row: Sequence[str]) -> bool:
        if not row:
            return False
        first = str(row[0]).strip()
        return first in {"团队汇总", "汇总"}

    def _calc_column_widths(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        header_font: QFont,
        body_font: QFont,
    ) -> list[int]:
        header_fm = QFontMetrics(header_font)
        body_fm = QFontMetrics(body_font)

        widths: list[int] = []
        for col, header in enumerate(headers):
            max_width = header_fm.horizontalAdvance(header)
            for row in rows:
                text = row[col] if col < len(row) else ""
                max_width = max(max_width, body_fm.horizontalAdvance(str(text)))

            min_width = 90
            if header in {"日期", "客户经理"}:
                min_width = 120
            elif "金额" in header or "目标" in header:
                min_width = 130
            elif "率" in header:
                min_width = 120

            widths.append(max(min_width, min(360, max_width + 24)))
        return widths

    def _render_table_image(
        self,
        *,
        title: str,
        info_line: str,
        alert_summary: Sequence[str],
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        cell_styles: Sequence[Sequence[dict]] | None = None,
    ) -> QImage:
        margin = 20
        title_h = 38
        info_h = 26
        alert_lines = [str(item) for item in (alert_summary or []) if str(item).strip()]
        alert_h = 0 if not alert_lines else 30 * ((len(alert_lines) + 2) // 3)
        header_h = 36
        row_h = 32

        title_font = QFont("Microsoft YaHei", 14)
        title_font.setBold(True)

        info_font = QFont("Microsoft YaHei", 10)
        header_font = QFont("Microsoft YaHei", 10)
        header_font.setBold(True)
        body_font = QFont("Microsoft YaHei", 10)

        widths = self._calc_column_widths(headers, rows, header_font, body_font)
        table_width = sum(widths)
        table_height = header_h + len(rows) * row_h

        image_width = margin * 2 + table_width
        image_height = margin * 2 + title_h + info_h + alert_h + table_height

        image = QImage(image_width, image_height, QImage.Format_ARGB32)
        image.fill(QColor("#FFFFFF"))

        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing, False)

        # 标题 + logo
        logo = self._scaled_logo(30)
        title_x = margin
        if logo is not None:
            logo_y = margin + max(0, (title_h - logo.height()) // 2)
            painter.drawImage(title_x, logo_y, logo)
            title_x += logo.width() + 10

        painter.setPen(QColor("#1F2937"))
        painter.setFont(title_font)
        painter.drawText(QRect(title_x, margin, table_width - (title_x - margin), title_h), Qt.AlignLeft | Qt.AlignVCenter, title)

        # 基础信息
        painter.setPen(QColor("#4B5563"))
        painter.setFont(info_font)
        painter.drawText(QRect(title_x, margin + title_h, table_width - (title_x - margin), info_h), Qt.AlignLeft | Qt.AlignVCenter, info_line)

        if alert_lines:
            painter.setFont(info_font)
            for line_idx in range(0, len(alert_lines), 3):
                text = "  |  ".join(alert_lines[line_idx:line_idx + 3])
                y = margin + title_h + info_h + (line_idx // 3) * 30
                painter.setPen(QColor("#7A111A"))
                painter.drawText(QRect(title_x, y, table_width - (title_x - margin), 28), Qt.AlignLeft | Qt.AlignVCenter, text)

        table_top = margin + title_h + info_h + alert_h

        header_bg = QColor("#EFF6FF")
        grid_color = QColor("#CBD5E1")
        alt_bg = QColor("#F8FAFC")

        # 绘制表头
        x = margin
        painter.setFont(header_font)
        for col, header in enumerate(headers):
            w = widths[col]
            rect = QRect(x, table_top, w, header_h)
            painter.fillRect(rect, header_bg)
            painter.setPen(QPen(grid_color, 1))
            painter.drawRect(rect)
            painter.setPen(QColor("#111827"))
            painter.drawText(rect.adjusted(8, 0, -8, 0), Qt.AlignVCenter | Qt.AlignLeft, str(header))
            x += w

        # 绘制数据行
        painter.setFont(body_font)
        for row_idx, row in enumerate(rows):
            row_top = table_top + header_h + row_idx * row_h
            x = margin
            is_summary_row = self._is_summary_row(row)
            if is_summary_row:
                painter.fillRect(QRect(margin, row_top, table_width, row_h), QColor("#0B3D91"))
            elif row_idx % 2 == 1:
                painter.fillRect(QRect(margin, row_top, table_width, row_h), alt_bg)

            row_font = QFont(body_font)
            if is_summary_row:
                row_font.setBold(True)
            painter.setFont(row_font)
            for col in range(len(headers)):
                text = row[col] if col < len(row) else ""
                w = widths[col]
                rect = QRect(x, row_top, w, row_h)
                if not is_summary_row and cell_styles is not None:
                    style = cell_styles[row_idx][col] if row_idx < len(cell_styles) and col < len(cell_styles[row_idx]) else {}
                    bg = str(style.get("background", "")).strip()
                    if bg:
                        painter.fillRect(rect, QColor(bg))
                if is_summary_row:
                    painter.setPen(QPen(QColor("#07285E"), 2))
                else:
                    painter.setPen(QPen(grid_color, 1))
                painter.drawRect(rect)
                painter.setPen(QColor("#FFFFFF") if is_summary_row else QColor("#111827"))
                if self._is_numeric_text(str(text)):
                    align = Qt.AlignVCenter | Qt.AlignRight
                    text_rect = rect.adjusted(8, 0, -8, 0)
                else:
                    align = Qt.AlignVCenter | Qt.AlignLeft
                    text_rect = rect.adjusted(8, 0, -8, 0)
                painter.drawText(text_rect, align, str(text))
                x += w

        painter.end()
        return image

    def _compose_total_image(
        self,
        *,
        title: str,
        info_line: str,
        alert_summary: Sequence[str],
        part_images: Sequence[QImage],
    ) -> QImage:
        if not part_images:
            raise ValueError("没有可拼接的分图")

        margin = 20
        gap = 18
        title_h = 42
        info_h = 28
        alert_lines = [str(item) for item in (alert_summary or []) if str(item).strip()]
        alert_h = 0 if not alert_lines else 30 * ((len(alert_lines) + 2) // 3)

        title_font = QFont("Microsoft YaHei", 16)
        title_font.setBold(True)
        info_font = QFont("Microsoft YaHei", 10)

        logo = self._scaled_logo(34)
        logo_offset = (logo.width() + 10) if logo is not None else 0

        title_fm = QFontMetrics(title_font)
        info_fm = QFontMetrics(info_font)

        max_width = max(image.width() for image in part_images)
        max_width = max(
            max_width,
            title_fm.horizontalAdvance(title) + logo_offset + 20,
            info_fm.horizontalAdvance(info_line) + logo_offset + 20,
            max([info_fm.horizontalAdvance("  |  ".join(alert_lines[idx:idx + 3])) + logo_offset + 20 for idx in range(0, len(alert_lines), 3)] or [0]),
        )

        content_height = sum(image.height() for image in part_images) + gap * (len(part_images) - 1)
        canvas_width = max_width + margin * 2
        canvas_height = margin * 2 + title_h + info_h + alert_h + content_height

        canvas = QImage(canvas_width, canvas_height, QImage.Format_ARGB32)
        canvas.fill(QColor("#FFFFFF"))

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.Antialiasing, True)

        title_x = margin
        if logo is not None:
            logo_y = margin + max(0, (title_h - logo.height()) // 2)
            painter.drawImage(title_x, logo_y, logo)
            title_x += logo.width() + 10

        painter.setPen(QColor("#111827"))
        painter.setFont(title_font)
        painter.drawText(QRect(title_x, margin, max_width - (title_x - margin), title_h), Qt.AlignLeft | Qt.AlignVCenter, title)

        painter.setPen(QColor("#4B5563"))
        painter.setFont(info_font)
        painter.drawText(QRect(title_x, margin + title_h, max_width - (title_x - margin), info_h), Qt.AlignLeft | Qt.AlignVCenter, info_line)

        if alert_lines:
            painter.setPen(QColor("#7A111A"))
            for line_idx in range(0, len(alert_lines), 3):
                text = "  |  ".join(alert_lines[line_idx:line_idx + 3])
                y_line = margin + title_h + info_h + (line_idx // 3) * 30
                painter.drawText(QRect(title_x, y_line, max_width - (title_x - margin), 28), Qt.AlignLeft | Qt.AlignVCenter, text)

        y = margin + title_h + info_h + alert_h
        for idx, image in enumerate(part_images):
            x = margin + (max_width - image.width()) // 2
            painter.drawImage(x, y, image)
            y += image.height()
            if idx < len(part_images) - 1:
                painter.setPen(QPen(QColor("#D1D5DB"), 1))
                painter.drawLine(margin, y + gap // 2, margin + max_width, y + gap // 2)
                y += gap

        painter.end()
        return canvas
