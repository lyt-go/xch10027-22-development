"""海气观测领域服务：链接海流测量和模型模拟，提供气象驱动数据。

新增静风与失联核验：
- 零风速必须能追溯到当时有效的同站资料（人工静风读数或自动观测零值），
  邻站静风、设备失联时段不得混成该站该时刻的零值；
- 没有有效资料的时刻保留为「待补采」，禁止以默认零填入正在验证的模型。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.cross_module import CrossModule
from app.store import store

# 合法资料来源与有效性取值
SOURCE_MANUAL = "人工观测"
SOURCE_AUTO = "自动观测"
SOURCE_OFFLINE = "设备失联"
VALID_SOURCES = (SOURCE_MANUAL, SOURCE_AUTO, SOURCE_OFFLINE)
VALIDITY_VALID = "有效"
VALIDITY_GAP = "待补采"
VALIDITY_INVALID = "无效"
VALIDITY_CHOICES = (VALIDITY_VALID, VALIDITY_GAP, VALIDITY_INVALID)


def parse_wind_speed(value: Any) -> float | None:
    """把 '0m/s' 之类的读数解析成数值；空读数返回 None（缺测，而非零）。"""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text.replace("m/s", "").strip())
    except (ValueError, TypeError):
        return None


class MeteorologicalObsService(BaseModuleService):
    MODULE = "meteorological_obs"
    ENTITY = "气象数据"
    OPERATION_TERM = "记录数据"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "观测站点", "风速读数", "风向数据", "气温读数", "气压读数", "相对湿度",
        "观测时间", "数据来源", "核验状态", "资料有效性", "核验人", "备注说明",
    ]
    REQUIRED_FIELDS = ["观测站点", "数据来源", "观测时间"]
    STATUS_ORDER = ["待观测", "已记录", "已同步", "静风已核验", "设备失联", "恶劣海况"]
    ACTION_RULES = {
        "记录数据": "已记录",
        "同步上传": "已同步",
        "静风核验": "静风已核验",
        "失联登记": "设备失联",
        "离线排查": "设备失联",
        "标记恶劣": "恶劣海况",
    }
    NEGATIVE_ACTIONS = ["失联登记"]

    # ── 登记：零风速出处校验 ────────────────────────────────

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        errors = self._validate_values(values)
        if errors:
            return None, errors
        with store.edit(self.MODULE):
            return self._create_entry(values)

    def _validate_values(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        source = str(values.get("数据来源") or "").strip()
        if source and source not in VALID_SOURCES:
            errors.append(f"数据来源仅支持：{'、'.join(VALID_SOURCES)}")
        validity = str(values.get("资料有效性") or "").strip()
        if validity and validity not in VALIDITY_CHOICES:
            errors.append(f"资料有效性仅支持：{'、'.join(VALIDITY_CHOICES)}")
        site = str(values.get("观测站点") or "").strip()
        observed_at = str(values.get("观测时间") or "").strip()
        wind = parse_wind_speed(values.get("风速读数"))
        if wind is not None and wind == 0:
            # 零风速只能归给当时有效的同站来源；失联/待补采不得携带零值。
            if not source:
                errors.append("零风速必须登记数据来源（人工观测或自动观测），无有效资料的时刻保留为待补采")
            elif source == SOURCE_OFFLINE:
                errors.append("设备失联时刻没有有效观测，不得登记零风速，应保留为待补采")
            elif str(validity) == VALIDITY_GAP:
                errors.append("待补采时刻不得填入零风速")
            elif site and observed_at and self._same_slot_exists(site, observed_at):
                errors.append(f"{site} 在 {observed_at} 已存在同站观测，禁止重复占用该时刻")
        if site and observed_at and source:
            if any(
                str(r.get("观测站点", "")) == site
                and str(r.get("观测时间", "")) == observed_at
                and r.get("资料有效性") == VALIDITY_VALID
                for r in store.rows(self.MODULE)
            ):
                errors.append(f"{site} 在 {observed_at} 已有有效资料，该时刻不得重复登记")
        return errors

    def _same_slot_exists(self, site: str, observed_at: str) -> bool:
        return any(
            str(r.get("观测站点", "")) == site
            and str(r.get("观测时间", "")) == observed_at
            for r in store.rows(self.MODULE)
        )

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f) or "").strip()]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry: dict[str, Any] = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field, "") for field in self.LIST_FIELDS})
        source = str(values.get("数据来源") or "").strip()
        wind = parse_wind_speed(values.get("风速读数"))
        if source == SOURCE_OFFLINE:
            entry["status"] = "设备失联"
            entry["资料有效性"] = values.get("资料有效性") or VALIDITY_GAP
            entry["核验状态"] = values.get("核验状态") or "失联迟报"
        elif wind is not None and wind == 0:
            entry["status"] = "静风已核验"
            entry["资料有效性"] = VALIDITY_VALID
            entry["核验状态"] = values.get("核验状态") or "已校验"
        else:
            entry["status"] = self.STATUS_ORDER[0]
            entry["资料有效性"] = values.get("资料有效性") or (
                VALIDITY_GAP if wind is None else VALIDITY_VALID
            )
            entry["核验状态"] = values.get("核验状态") or "待核验"
        entry["pending"] = entry["status"] in ("待观测", "已记录")
        entry["abnormal"] = entry["status"] == "设备失联"
        rows.append(entry)
        return entry, []

    # ── 动作：静风核验 / 失联登记 / 离线排查 ─────────────────

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "静风核验":
            wind = parse_wind_speed(entry.get("风速读数"))
            if wind is None:
                return None, "缺测时刻不能做静风核验，应安排补采"
            if wind != 0:
                return None, f"风速读数为 {entry.get('风速读数')}，不是零风速，不能按静风核验"
            source = str(entry.get("数据来源") or "").strip()
            if source not in (SOURCE_MANUAL, SOURCE_AUTO):
                return None, "静风零值必须来自当时有效的同站人工观测或自动观测"
            entry["核验状态"] = "已校验"
            entry["资料有效性"] = VALIDITY_VALID
        elif action == "失联登记":
            wind = parse_wind_speed(entry.get("风速读数"))
            if wind is not None and wind == 0:
                return None, "已有零风速读数的时刻不能改判失联，零风速必须有同站有效出处"
            entry["数据来源"] = SOURCE_OFFLINE
            entry["风速读数"] = ""
            entry["核验状态"] = "失联迟报"
            entry["资料有效性"] = VALIDITY_GAP
        elif action == "离线排查":
            if entry.get("status") != "设备失联":
                return None, "仅设备失联时刻可登记离线排查"
            entry["核验状态"] = "离线排查中"
            entry["资料有效性"] = VALIDITY_GAP
        elif action == "同步上传":
            if entry.get("资料有效性") == VALIDITY_GAP:
                return None, "待补采时刻没有有效资料，不能同步上传"

        entry["status"] = target
        entry["pending"] = target in ("待观测", "已记录")
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS or target == "设备失联"
        self._on_status_change(entry_id, action, target)
        return entry, f"{self.ENTITY}已{action}"

    # ── 查询增强 ───────────────────────────────────────────

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(filters=filters, keyword=keyword, status=status, page=page, size=size)
        for item in items:
            site = item.get("观测站点", "")
            models = CrossModule.models_linked_to_station(store, site)
            current = CrossModule.current_by_station(store, site)
            item["_link_model"] = len(models)
            item["_link_current"] = len(current)
            wind = parse_wind_speed(item.get("风速读数"))
            if wind is not None and wind == 0 and item.get("资料有效性") == VALIDITY_VALID:
                item["_wind_judgment"] = "静风零值（同站有效）"
            elif item.get("status") == "设备失联" or item.get("资料有效性") == VALIDITY_GAP:
                item["_wind_judgment"] = "待补采（禁止默认零）"
            else:
                item["_wind_judgment"] = "有效非零观测"
        return items, total

    # ── 供验证服务复用的判定原语 ────────────────────────────

    @staticmethod
    def valid_zero_minutes(station: str) -> set[str]:
        """该站持有同站有效零风速出处的时刻集合。"""
        result: set[str] = set()
        for row in store.rows("meteorological_obs"):
            if str(row.get("观测站点", "")) != station:
                continue
            if row.get("资料有效性") != VALIDITY_VALID:
                continue
            wind = parse_wind_speed(row.get("风速读数"))
            if wind is not None and wind == 0:
                result.add(str(row.get("观测时间", "")))
        return result
