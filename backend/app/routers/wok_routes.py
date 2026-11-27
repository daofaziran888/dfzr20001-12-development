"""锅班接手指令路由：接手签、实物受理、当面转手、恢复办结与送料清单。

路径前缀 /api/wok 为固定前缀，需在通用资源路由 /api/{module} 之前注册，
避免被动态模块路由抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.withering import WitheringService
from app.services.wok_handover import wok_handover_service

router = APIRouter(prefix="/api/wok", tags=["锅班接手"])


class ValuesPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    request_id: str = ""


class TransferPayload(BaseModel):
    移交人: str
    接交人: str
    移交人签认: str
    接交人签认: str
    备注: str = ""


class ResumePayload(BaseModel):
    经手人: str
    request_id: str = ""
    values: dict[str, Any] = Field(default_factory=dict)


def _ensure(result: tuple[dict[str, Any] | None, str]) -> dict[str, Any]:
    entry, message = result
    if entry is None:
        raise HTTPException(status_code=400, detail=message)
    return {"ok": True, "message": message, "entry": entry}


# ── 锅位与资格 ──

@router.get("/stations")
def list_stations() -> dict[str, Any]:
    return {"ok": True, "items": wok_handover_service.list_stations()}


@router.get("/qualifications")
def list_qualifications(锅位编号: str | None = None, 班次: str | None = None) -> dict[str, Any]:
    return {"ok": True,
            "items": wok_handover_service.list_qualifications(锅位编号, 班次)}


# ── 锅班接手签 ──

@router.post("/tickets")
def issue_ticket(payload: ValuesPayload) -> dict[str, Any]:
    return _ensure(wok_handover_service.issue_ticket(payload.values))


@router.get("/tickets")
def list_tickets() -> dict[str, Any]:
    return {"ok": True, "items": wok_handover_service.list_tickets()}


# ── 萎凋送料清单 ──

@router.get("/feed-list")
def feed_list() -> dict[str, Any]:
    return {"ok": True, "items": WitheringService().get_feed_list()}


# ── 实物接手（受理）──

@router.post("/intakes")
def accept_material(payload: ValuesPayload) -> dict[str, Any]:
    return _ensure(wok_handover_service.accept_material(payload.values, payload.request_id))


@router.get("/intakes")
def list_intakes() -> dict[str, Any]:
    return {"ok": True, "items": wok_handover_service.list_intakes()}


@router.get("/intakes/{intake_id}")
def get_intake(intake_id: int) -> dict[str, Any]:
    intake = wok_handover_service.get_intake(intake_id)
    if intake is None:
        raise HTTPException(status_code=404, detail=f"受理记录 {intake_id} 不存在")
    return {"ok": True, "entry": intake}


# ── 受理号回查：继续办结 / 已有接续人 / 已办结 ──

@router.get("/requests/{request_no}")
def get_request_status(request_no: str) -> dict[str, Any]:
    detail = wok_handover_service.get_request_status(request_no)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"受理号 {request_no} 不存在")
    return {"ok": True, "detail": detail}


# ── 当面签清转手 ──

@router.get("/transfers")
def list_transfers() -> dict[str, Any]:
    return {"ok": True, "items": wok_handover_service.list_transfers()}


@router.post("/intakes/{intake_id}/transfer")
def transfer_material(intake_id: int, payload: TransferPayload) -> dict[str, Any]:
    return _ensure(wok_handover_service.transfer_material(intake_id, payload.model_dump()))


# ── 恢复办结：凭受理号恢复那笔尚未写入的已受理请求 ──

@router.post("/requests/{request_no}/resume")
def resume_request(request_no: str, payload: ResumePayload) -> dict[str, Any]:
    return _ensure(wok_handover_service.resume_intake(
        request_no, payload.经手人, payload.request_id, payload.values))


@router.post("/intakes/{intake_id}/complete")
def complete_intake(intake_id: int, payload: ResumePayload) -> dict[str, Any]:
    return _ensure(wok_handover_service.complete_intake(
        intake_id, payload.经手人, payload.request_id, payload.values))
