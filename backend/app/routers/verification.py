"""模型验证专用接口：海风观测判定、整段/限定受理、重开验证、补采任务与历史追溯。

与通用资源路由分开，避免把内部登记簿（model_verification、supplement_task）
暴露成普通业务模块。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.verification import verification_service

router = APIRouter(prefix="/api/verification", tags=["模型验证"])


class FullVerificationPayload(BaseModel):
    operator: str | None = None
    remark: str | None = None


class LimitedVerificationPayload(BaseModel):
    start: str
    end: str
    operator: str | None = None
    remark: str | None = None


class ReopenPayload(BaseModel):
    operator: str | None = None
    remark: str | None = None


@router.get("/models/{model_id}/wind-judgment")
def wind_judgment(model_id: int, start: str | None = None, end: str | None = None) -> dict:
    """从验证接口查询逐分钟海风观测判定（同站来源、零值出处、邻站排除）。"""
    try:
        return verification_service.wind_judgment(model_id, start, end)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/models/{model_id}/full")
def register_full(model_id: int, payload: FullVerificationPayload) -> dict:
    """按整段受理原申请时窗；缺测则验证受阻并生成补采任务。"""
    try:
        return verification_service.register_full(model_id, payload.operator, payload.remark)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/models/{model_id}/limited")
def register_limited(model_id: int, payload: LimitedVerificationPayload) -> dict:
    """把有证据的区段抽出做限定验证，用于航前判断。"""
    try:
        return verification_service.register_limited(
            model_id, payload.start, payload.end, payload.operator, payload.remark
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/models/{model_id}/reopen")
def reopen(model_id: int, payload: ReopenPayload) -> dict:
    """重新打开模型详情后在原申请点重开验证，沿用原时窗与送验链路。"""
    try:
        return verification_service.reopen(model_id, payload.operator, payload.remark)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/models/{model_id}/supplement-tasks")
def supplement_tasks(model_id: int) -> dict:
    """查询补采任务：任务只覆盖缺测/失联时刻，不含已有合格资料的时刻。"""
    try:
        return verification_service.list_supplement_tasks(model_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/models/{model_id}/history")
def verification_history(model_id: int) -> dict:
    """历史追溯：采用了哪份人工/自动资料、离线排查如何分开留存。"""
    try:
        return verification_service.history(model_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
