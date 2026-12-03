"""模型模拟领域服务：整合海流和海气数据，运行海洋数值模型并输出模拟结果。

验证动作（整段受理/限定验证/重开验证）交由 VerificationService 落登记簿，
本服务只负责模型记录自身的字段与状态流转。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.cross_module import CrossModule
from app.services.verification import verification_service
from app.store import store


class ModelSimulationService(BaseModuleService):
    MODULE = "model_simulation"
    ENTITY = "模拟记录"
    OPERATION_TERM = "开始模拟"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "模拟主题", "模型类型", "输入参数", "模拟结果", "验证状态", "操作人",
        "模拟日期", "关联站点", "验证时窗开始", "验证时窗结束", "验证受理方式", "备注说明",
    ]
    REQUIRED_FIELDS = ["模拟主题", "模型类型", "输入参数"]
    STATUS_ORDER = ["待模拟", "模拟中", "已提交", "验证受阻", "限定验证", "已验证"]
    ACTION_RULES = {
        "开始模拟": "模拟中",
        "提交结果": "已提交",
        "整段受理": "验证受阻",
        "限定验证": "限定验证",
        "重开验证": "已提交",
        "验证结果": "已验证",
    }
    NEGATIVE_ACTIONS = []
    # 由验证服务统一处理的动作，通用动作骨架不直接改状态。
    VERIFICATION_ACTIONS = {"整段受理", "限定验证", "重开验证"}

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(filters=filters, keyword=keyword, status=status, page=page, size=size)
        for item in items:
            theme = item.get("模拟主题", "")
            stations = CrossModule.stations(store)
            linked = [s.get("站点名称") for s in stations if theme in s.get("站点名称", "")]
            meteo_count = sum(len(CrossModule.meteo_by_station(store, s.get("站点名称", "")))
                              for s in stations if theme in s.get("站点名称", ""))
            item["_linked_stations"] = len(linked)
            item["_meteo_data"] = meteo_count
            if item.get("关联站点"):
                item["_verification"] = verification_service.model_summary(item["id"])
        return items, total

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        if action in self.VERIFICATION_ACTIONS:
            return verification_service.dispatch_model_action(entry_id, action, remark)
        return super().run_action(entry_id, action)

    def cross_module_snapshot(self) -> dict:
        rows = store.rows(self.MODULE)
        verified = len([r for r in rows if r.get("status") == "已验证"])
        limited = len([r for r in rows if r.get("验证受理方式") == "限定验证"])
        blocked = len([r for r in rows if r.get("status") == "验证受阻"])
        return {
            "model_count": len(rows),
            "verified": verified,
            "limited_verification": limited,
            "blocked": blocked,
        }
