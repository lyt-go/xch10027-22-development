"""模型验证领域服务：海风观测判定、整段/限定验证受理、重开与补采任务管理。

核心规则：
1. 零风速只能引用当时有效的同站人工/自动资料；邻站静风、失联时段一律排除；
2. 没有有效资料的时刻判定为缺测/失联，保留待补采，不向模型填默认零；
3. 整段受理时窗内只要存在缺测即「验证受阻」并为缺测时刻生成补采任务，
   补采任务不得占用已有合格资料的时刻；
4. 业务允许把有证据的连续区段抽出做「限定验证」，用于航前判断；
5. 每次受理/重开都留痕，并能追溯采用了哪份人工或自动资料、哪条离线排查。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.services.meteorological_obs import (
    MeteorologicalObsService,
    SOURCE_AUTO,
    SOURCE_MANUAL,
    SOURCE_OFFLINE,
    VALIDITY_GAP,
    VALIDITY_VALID,
    parse_wind_speed,
)
from app.store import store

VERIFICATION_MODULE = "model_verification"
SUPPLEMENT_MODULE = "supplement_task"
MODEL_MODULE = "model_simulation"
METEO_MODULE = "meteorological_obs"

JUDGMENT_CALM = "静风零值"
JUDGMENT_OBSERVED = "有效观测"
JUDGMENT_OFFLINE = "设备失联"
JUDGMENT_MISSING = "待补采"
GAP_JUDGMENTS = (JUDGMENT_OFFLINE, JUDGMENT_MISSING)

TIME_FMT = "%Y-%m-%d %H:%M"


def _parse_minute(value: str) -> datetime:
    return datetime.strptime(str(value).strip(), TIME_FMT)


def _format_minute(value: datetime) -> str:
    return value.strftime(TIME_FMT)


def expand_minutes(start: str, end: str) -> list[str]:
    """展开闭区间逐分钟时刻，如 05:00–05:19 共 20 个时刻。"""
    start_dt, end_dt = _parse_minute(start), _parse_minute(end)
    if end_dt < start_dt:
        raise ValueError("验证时窗结束早于开始")
    minutes = []
    cursor = start_dt
    while cursor <= end_dt:
        minutes.append(_format_minute(cursor))
        cursor += timedelta(minutes=1)
    return minutes


class VerificationService:
    # ── 模型/时窗解析 ──────────────────────────────────────

    def _require_model(self, model_id: int) -> dict[str, Any]:
        model = store.find(MODEL_MODULE, model_id)
        if model is None:
            raise LookupError(f"模拟记录 {model_id} 不存在或已归档")
        return model

    def _window_of(self, model: dict[str, Any], start: str | None, end: str | None) -> tuple[str, str]:
        start = start or model.get("验证时窗开始")
        end = end or model.get("验证时窗结束")
        if not start or not end:
            raise ValueError("模型未登记验证时窗，请先在模型记录中填写验证时窗开始与结束")
        expand_minutes(start, end)  # 校验格式与区间
        return str(start), str(end)

    # ── 海风观测逐分钟判定（同站来源、零值出处） ────────────

    def _meteo_index(self, station: str) -> dict[str, list[dict[str, Any]]]:
        index: dict[str, list[dict[str, Any]]] = {}
        for row in store.rows(METEO_MODULE):
            if str(row.get("观测站点", "")) == station:
                index.setdefault(str(row.get("观测时间", "")), []).append(row)
        return index

    def judge_minute(self, station: str, minute: str,
                     meteo_index: dict[str, list[dict[str, Any]]] | None = None) -> dict[str, Any]:
        """单个时刻的海风观测判定。只采信同站资料，邻站记录不参与。"""
        index = meteo_index if meteo_index is not None else self._meteo_index(station)
        same_station = index.get(minute, [])
        valid_rows = [r for r in same_station if r.get("资料有效性") == VALIDITY_VALID]
        offline_rows = [
            r for r in same_station
            if r.get("status") == "设备失联"
            or r.get("资料有效性") == VALIDITY_GAP
            or r.get("数据来源") == SOURCE_OFFLINE
        ]

        if valid_rows:
            row = valid_rows[0]
            wind = parse_wind_speed(row.get("风速读数"))
            judgment = JUDGMENT_CALM if wind is not None and wind == 0 else JUDGMENT_OBSERVED
            return {
                "minute": minute,
                "judgment": judgment,
                "usable": True,
                "station": station,
                "source": row.get("数据来源", ""),
                "wind_speed": row.get("风速读数", ""),
                "verify_status": row.get("核验状态", ""),
                "evidence_id": row.get("id"),
                "evidence_note": f"{row.get('数据来源', '')}资料# {row.get('id')}（{row.get('核验状态', '')}）",
            }
        if offline_rows:
            row = offline_rows[0]
            return {
                "minute": minute,
                "judgment": JUDGMENT_OFFLINE,
                "usable": False,
                "station": station,
                "source": row.get("数据来源", SOURCE_OFFLINE),
                "wind_speed": "",
                "verify_status": row.get("核验状态", "失联迟报"),
                "evidence_id": row.get("id"),
                "evidence_note": f"失联迟报资料# {row.get('id')}：{row.get('备注说明', '')}",
            }
        return {
            "minute": minute,
            "judgment": JUDGMENT_MISSING,
            "usable": False,
            "station": station,
            "source": "",
            "wind_speed": "",
            "verify_status": "",
            "evidence_id": None,
            "evidence_note": "无任何同站有效资料，保留待补采，禁止默认零",
        }

    def wind_judgment(self, model_id: int, start: str | None = None, end: str | None = None) -> dict[str, Any]:
        """验证接口：逐分钟海风观测判定，并显式标注被排除的邻站资料。"""
        model = self._require_model(model_id)
        station = str(model.get("关联站点") or "").strip()
        if not station:
            raise ValueError("模型未登记关联站点，无法核验海风观测")
        start, end = self._window_of(model, start, end)
        minutes = expand_minutes(start, end)
        index = self._meteo_index(station)

        timeline = [self.judge_minute(station, minute, index) for minute in minutes]
        calm = [t for t in timeline if t["judgment"] == JUDGMENT_CALM]
        observed = [t for t in timeline if t["judgment"] == JUDGMENT_OBSERVED]
        gaps = [t for t in timeline if t["judgment"] in GAP_JUDGMENTS]

        # 邻站同时刻资料：只展示并标记排除，绝不并入判定。
        station_ids = {str(s.get("站点名称", "")) for s in store.rows("station_register")}
        neighbor_names = sorted(name for name in station_ids if name and name != station)
        excluded_neighbors = []
        for row in store.rows(METEO_MODULE):
            site = str(row.get("观测站点", ""))
            if site in neighbor_names and str(row.get("观测时间", "")) in minutes:
                excluded_neighbors.append({
                    "minute": row.get("观测时间", ""),
                    "station": site,
                    "wind_speed": row.get("风速读数", ""),
                    "source": row.get("数据来源", ""),
                    "reason": "邻站资料不得混入本模型核验时刻",
                })

        evidenced_minutes = sorted(t["minute"] for t in timeline if t["usable"])
        evidenced_ranges = self._compress_ranges(evidenced_minutes)
        return {
            "model_id": model_id,
            "model_theme": model.get("模拟主题", ""),
            "station": station,
            "window_start": start,
            "window_end": end,
            "total_minutes": len(minutes),
            "counts": {
                JUDGMENT_CALM: len(calm),
                JUDGMENT_OBSERVED: len(observed),
                JUDGMENT_OFFLINE: len([t for t in timeline if t["judgment"] == JUDGMENT_OFFLINE]),
                JUDGMENT_MISSING: len([t for t in timeline if t["judgment"] == JUDGMENT_MISSING]),
            },
            "timeline": timeline,
            "evidenced_ranges": evidenced_ranges,
            "excluded_neighbor_records": excluded_neighbors,
            "neighbor_excluded_count": len(excluded_neighbors),
            "ready_for_full_verification": not gaps,
            "ready_for_limited_verification": bool(evidenced_ranges),
        }

    @staticmethod
    def _compress_ranges(minutes: list[str]) -> list[dict[str, str]]:
        """把连续时刻压缩成区段，供限定验证抽取。"""
        if not minutes:
            return []
        ranges: list[dict[str, str]] = []
        start = prev = _parse_minute(minutes[0])
        for text in minutes[1:]:
            current = _parse_minute(text)
            if current == prev + timedelta(minutes=1):
                prev = current
                continue
            ranges.append({"start": _format_minute(start), "end": _format_minute(prev)})
            start = prev = current
        ranges.append({"start": _format_minute(start), "end": _format_minute(prev)})
        return ranges

    # ── 登记簿写入 ─────────────────────────────────────────

    @staticmethod
    def _next_id(rows: list[dict[str, Any]]) -> int:
        return max((int(r.get("id", 0)) for r in rows), default=0) + 1

    def _append_verification(self, record: dict[str, Any]) -> dict[str, Any]:
        with store.edit(VERIFICATION_MODULE):
            rows = store.rows(VERIFICATION_MODULE)
            record["id"] = self._next_id(rows)
            rows.append(record)
        return record

    def _citations(self, station: str, minutes: list[str]) -> list[dict[str, Any]]:
        """收集时窗内被采用的同站人工/自动资料清单，供历史追溯。"""
        wanted = set(minutes)
        citations = []
        for row in store.rows(METEO_MODULE):
            if (str(row.get("观测站点", "")) == station
                    and str(row.get("观测时间", "")) in wanted
                    and row.get("资料有效性") == VALIDITY_VALID):
                citations.append({
                    "meteo_id": row.get("id"),
                    "minute": row.get("观测时间", ""),
                    "source": row.get("数据来源", ""),
                    "wind_speed": row.get("风速读数", ""),
                    "verify_status": row.get("核验状态", ""),
                    "verifier": row.get("核验人", ""),
                })
        return sorted(citations, key=lambda item: item["minute"])

    # ── 补采任务：不得占用已有合格资料的时刻 ────────────────

    def _ensure_supplement_tasks(self, model_id: int, station: str, gap_minutes: list[str],
                                 window_start: str, window_end: str) -> list[dict[str, Any]]:
        created: list[dict[str, Any]] = []
        with store.edit(SUPPLEMENT_MODULE):
            rows = store.rows(SUPPLEMENT_MODULE)
            occupied = {
                (str(r.get("model_id")), str(r.get("station")), str(r.get("target_minute")))
                for r in rows if r.get("状态") in ("待补采", "补采中")
            }
            calm_zero = MeteorologicalObsService.valid_zero_minutes(station)
            index = self._meteo_index(station)
            for minute in gap_minutes:
                key = (str(model_id), station, minute)
                if key in occupied:
                    continue
                # 已有合格资料（含已核验静风零值）的时刻禁止再派补采。
                judged = self.judge_minute(station, minute, index)
                if judged["usable"] or minute in calm_zero:
                    continue
                task = {
                    "id": self._next_id(rows),
                    "model_id": model_id,
                    "station": station,
                    "target_minute": minute,
                    "window_start": window_start,
                    "window_end": window_end,
                    "状态": "待补采",
                    "班次": "接班组",
                    "异常原因": judged["judgment"],
                    "证据出处": judged["evidence_note"],
                    "备注说明": "仅补采缺测/失联时刻，不占用已有合格资料时刻",
                    "pending": True,
                    "abnormal": False,
                }
                rows.append(task)
                created.append(task)
        return created

    def list_supplement_tasks(self, model_id: int) -> dict[str, Any]:
        rows = [r for r in store.rows(SUPPLEMENT_MODULE) if str(r.get("model_id")) == str(model_id)]
        rows = sorted(rows, key=lambda r: str(r.get("target_minute", "")))
        return {
            "model_id": model_id,
            "total": len(rows),
            "open": len([r for r in rows if r.get("状态") in ("待补采", "补采中")]),
            "tasks": rows,
        }

    # ── 整段受理 ───────────────────────────────────────────

    def register_full(self, model_id: int, operator: str | None = None, remark: str | None = None) -> dict[str, Any]:
        model = self._require_model(model_id)
        station = str(model.get("关联站点") or "").strip()
        start, end = self._window_of(model, None, None)
        judgment = self.wind_judgment(model_id, start, end)
        minutes = [t["minute"] for t in judgment["timeline"]]
        gap_minutes = [t["minute"] for t in judgment["timeline"] if t["judgment"] in GAP_JUDGMENTS]
        attempt = self._attempt_no(model_id) + 1

        if gap_minutes:
            target_status = "验证受阻"
            outcome = "验证受阻"
            tasks = self._ensure_supplement_tasks(model_id, station, gap_minutes, start, end)
            message = (f"时窗 {start} 至 {end} 存在 {len(gap_minutes)} 个缺测/失联时刻，"
                       f"整段验证受阻；已生成/保留 {len(tasks)} 条补采任务，模型未填入默认零")
        else:
            target_status = "已验证"
            outcome = "通过验证"
            tasks = []
            self._close_supplement_tasks(model_id)
            message = f"时窗 {start} 至 {end} 全部时刻均有同站有效资料，整段验证通过"

        record = self._append_verification({
            "model_id": model_id,
            "model_theme": model.get("模拟主题", ""),
            "station": station,
            "attempt_no": attempt,
            "受理方式": "整段受理",
            "window_start": start,
            "window_end": end,
            "limited_start": "",
            "limited_end": "",
            "outcome": outcome,
            "operator": operator or model.get("操作人", ""),
            "remark": remark or "",
            "total_minutes": judgment["total_minutes"],
            "usable_minutes": judgment["counts"][JUDGMENT_CALM] + judgment["counts"][JUDGMENT_OBSERVED],
            "gap_minutes": gap_minutes,
            "calm_zero_minutes": [t["minute"] for t in judgment["timeline"]
                                  if t["judgment"] == JUDGMENT_CALM],
            "citations": self._citations(station, minutes),
            "excluded_neighbor_records": judgment["excluded_neighbor_records"],
            "supplement_task_ids": [t["id"] for t in tasks],
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        self._update_model(model_id, target_status, "整段受理", outcome)
        return {"ok": True, "message": message, "verification": record,
                "supplement_tasks": tasks, "judgment": judgment}

    # ── 限定验证（航前判断） ───────────────────────────────

    def register_limited(self, model_id: int, start: str, end: str,
                         operator: str | None = None, remark: str | None = None) -> dict[str, Any]:
        model = self._require_model(model_id)
        station = str(model.get("关联站点") or "").strip()
        full_start, full_end = self._window_of(model, None, None)
        sub_minutes = expand_minutes(start, end)
        full_minutes = set(expand_minutes(full_start, full_end))
        if not set(sub_minutes).issubset(full_minutes):
            raise ValueError("限定验证区段必须落在模型原申请时窗之内")

        judgment = self.wind_judgment(model_id, start, end)
        gap_minutes = [t["minute"] for t in judgment["timeline"] if t["judgment"] in GAP_JUDGMENTS]
        if gap_minutes:
            raise ValueError(
                f"区段 {start} 至 {end} 仍有缺测/失联时刻 {gap_minutes}，"
                "限定验证只接受全部有证据的区段"
            )
        attempt = self._attempt_no(model_id) + 1
        record = self._append_verification({
            "model_id": model_id,
            "model_theme": model.get("模拟主题", ""),
            "station": station,
            "attempt_no": attempt,
            "受理方式": "限定验证",
            "window_start": full_start,
            "window_end": full_end,
            "limited_start": start,
            "limited_end": end,
            "outcome": "限定验证通过（可用于航前判断）",
            "operator": operator or model.get("操作人", ""),
            "remark": remark or "",
            "total_minutes": len(sub_minutes),
            "usable_minutes": len(sub_minutes),
            "gap_minutes": [],
            "calm_zero_minutes": [t["minute"] for t in judgment["timeline"]
                                  if t["judgment"] == JUDGMENT_CALM],
            "citations": self._citations(station, sub_minutes),
            "excluded_neighbor_records": judgment["excluded_neighbor_records"],
            "supplement_task_ids": [],
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        # 限定验证不关闭整段申请：原时窗其余缺测仍由整段受理/补采流程承接。
        self._update_model(model_id, "限定验证", "限定验证", "限定验证通过")
        message = (f"限定区段 {start} 至 {end} 共 {len(sub_minutes)} 分钟全部有同站证据，"
                   "可用于航前判断；原整段时窗的剩余缺测仍待补采")
        return {"ok": True, "message": message, "verification": record, "judgment": judgment}

    # ── 重开验证（同一送验动作延续原申请） ──────────────────

    def reopen(self, model_id: int, operator: str | None = None, remark: str | None = None) -> dict[str, Any]:
        model = self._require_model(model_id)
        if model.get("status") not in ("验证受阻", "限定验证", "已提交"):
            raise ValueError(f"模型当前状态为「{model.get('status')}」，无需重开验证")
        station = str(model.get("关联站点") or "").strip()
        start, end = self._window_of(model, None, None)
        judgment = self.wind_judgment(model_id, start, end)
        gap_minutes = [t["minute"] for t in judgment["timeline"] if t["judgment"] in GAP_JUDGMENTS]
        attempt = self._attempt_no(model_id) + 1
        tasks = self._ensure_supplement_tasks(
            model_id, station, gap_minutes, start, end
        ) if gap_minutes else []
        record = self._append_verification({
            "model_id": model_id,
            "model_theme": model.get("模拟主题", ""),
            "station": station,
            "attempt_no": attempt,
            "受理方式": "重开验证",
            "window_start": start,
            "window_end": end,
            "limited_start": "",
            "limited_end": "",
            "outcome": "验证已重开，沿用原申请时窗",
            "operator": operator or model.get("操作人", ""),
            "remark": remark or "结合失联迟报重新核验海风观测判定",
            "total_minutes": judgment["total_minutes"],
            "usable_minutes": judgment["counts"][JUDGMENT_CALM] + judgment["counts"][JUDGMENT_OBSERVED],
            "gap_minutes": gap_minutes,
            "calm_zero_minutes": [t["minute"] for t in judgment["timeline"]
                                  if t["judgment"] == JUDGMENT_CALM],
            "citations": self._citations(station, [t["minute"] for t in judgment["timeline"]]),
            "excluded_neighbor_records": judgment["excluded_neighbor_records"],
            "supplement_task_ids": [t["id"] for t in tasks],
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        self._update_model(model_id, "已提交", model.get("验证受理方式") or "整段受理", "待验证")
        message = (f"原验证已重开（第 {attempt} 次送验），时窗仍为 {start} 至 {end}；"
                   f"当前合格 {judgment['total_minutes'] - len(gap_minutes)} 分钟、缺测 {len(gap_minutes)} 分钟")
        return {"ok": True, "message": message, "verification": record,
                "supplement_tasks": tasks, "judgment": judgment}

    # ── 模型动作分派（资源接口进入） ───────────────────────

    def dispatch_model_action(self, model_id: int, action: str,
                              remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        try:
            if action == "整段受理":
                result = self.register_full(model_id, remark=remark)
            elif action == "限定验证":
                model = self._require_model(model_id)
                start, end = self._window_of(model, None, None)
                judgment = self.wind_judgment(model_id, start, end)
                if not judgment["evidenced_ranges"]:
                    return None, "时窗内没有任何有证据的连续区段，无法受理限定验证"
                chosen = judgment["evidenced_ranges"][0]
                result = self.register_limited(model_id, chosen["start"], chosen["end"], remark=remark)
            elif action == "重开验证":
                result = self.reopen(model_id, remark=remark)
            else:
                return None, f"验证服务不支持动作「{action}」"
        except (LookupError, ValueError) as exc:
            return None, str(exc)
        return self._require_model(model_id), result["message"]

    # ── 历史追溯：验证记录 + 离线排查 + 资料出处 ───────────

    def history(self, model_id: int) -> dict[str, Any]:
        model = self._require_model(model_id)
        station = str(model.get("关联站点") or "").strip()
        records = [r for r in store.rows(VERIFICATION_MODULE)
                   if str(r.get("model_id")) == str(model_id)]
        records = sorted(records, key=lambda r: (r.get("attempt_no", 0), r.get("id", 0)))
        offline_investigations = []
        for row in store.rows(METEO_MODULE):
            if (str(row.get("观测站点", "")) == station
                    and (row.get("status") == "设备失联"
                         or row.get("数据来源") == SOURCE_OFFLINE
                         or row.get("核验状态") in ("失联迟报", "离线排查中"))):
                offline_investigations.append({
                    "meteo_id": row.get("id"),
                    "minute": row.get("观测时间", ""),
                    "source": row.get("数据来源", SOURCE_OFFLINE),
                    "verify_status": row.get("核验状态", ""),
                    "validity": row.get("资料有效性", ""),
                    "note": row.get("备注说明", ""),
                    "classification": "离线排查（与模型采用资料分开留存）",
                })
        adopted_sources = {"人工观测": 0, "自动观测": 0}
        for record in records:
            for citation in record.get("citations", []):
                source = citation.get("source", "")
                if source in adopted_sources:
                    adopted_sources[source] += 1
        return {
            "model_id": model_id,
            "model_theme": model.get("模拟主题", ""),
            "station": station,
            "current_status": model.get("status", ""),
            "acceptance_mode": model.get("验证受理方式", ""),
            "verification_records": records,
            "attempt_count": len(records),
            "offline_investigations": sorted(offline_investigations,
                                             key=lambda item: str(item["minute"])),
            "adopted_source_usage": adopted_sources,
        }

    def model_summary(self, model_id: int) -> dict[str, Any]:
        """列表页用的轻量摘要，失败时返回空骨架，避免阻断列表渲染。"""
        try:
            model = self._require_model(model_id)
            if not model.get("关联站点"):
                return {}
            judgment = self.wind_judgment(model_id)
            records = [r for r in store.rows(VERIFICATION_MODULE)
                       if str(r.get("model_id")) == str(model_id)]
            return {
                "attempt_count": len(records),
                "total_minutes": judgment["total_minutes"],
                "gap_minutes": judgment["counts"][JUDGMENT_OFFLINE]
                + judgment["counts"][JUDGMENT_MISSING],
                "calm_zero_minutes": judgment["counts"][JUDGMENT_CALM],
                "neighbor_excluded": judgment["neighbor_excluded_count"],
                "ready_for_full": judgment["ready_for_full_verification"],
            }
        except (LookupError, ValueError):
            return {}

    # ── 内部工具 ───────────────────────────────────────────

    def _attempt_no(self, model_id: int) -> int:
        return len([r for r in store.rows(VERIFICATION_MODULE)
                    if str(r.get("model_id")) == str(model_id)])

    def _close_supplement_tasks(self, model_id: int) -> None:
        with store.edit(SUPPLEMENT_MODULE):
            for row in store.rows(SUPPLEMENT_MODULE):
                if str(row.get("model_id")) == str(model_id) and row.get("状态") in ("待补采", "补采中"):
                    row["状态"] = "已关闭"
                    row["备注说明"] = "整段验证通过，补采任务自动关闭"
                    row["pending"] = False

    def _update_model(self, model_id: int, status: str, acceptance: str, verification_status: str) -> None:
        with store.edit(MODEL_MODULE):
            model = store.find(MODEL_MODULE, model_id)
            if model is None:
                return
            model["status"] = status
            model["验证受理方式"] = acceptance
            model["验证状态"] = verification_status
            model["pending"] = status not in ("已验证",)
            model["abnormal"] = status == "验证受阻"


verification_service = VerificationService()
