"""标准效期迁移接口：迁移单、版本时间线、效期核对、回执、切换/回滚、证据找回。

路由在 ``app.main`` 中以三个等价前缀挂载：
``/api/standard-migration``（主用，前端）、``/api/standard_migration``（模块 key 风格）、
``/api/migration``（简称）。业务规则全部在 ``app.migration`` 领域层。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import JSONResponse

from app.migration.service import MigrationError, migration_service

router = APIRouter(tags=["标准效期迁移"])


def _ok(data: dict[str, Any], status_code: int = 200) -> dict[str, Any]:
    if isinstance(data, JSONResponse):
        return data
    return data


def _business_error(exc: MigrationError) -> JSONResponse:
    # 与全站动作接口一致：业务校验失败返回 200 + {ok:false,message}，便于前端统一提示。
    return JSONResponse(status_code=200, content={"ok": False, "message": str(exc)})


# ── 场景总览与重置 ──────────────────────────────────────────────────


@router.get("/scenario")
def scenario_overview() -> dict[str, Any]:
    """canonical 场景全貌：时间线、八项关键判定、证据包、待补训记录。"""
    return migration_service.scenario_overview()


@router.post("/scenario/reset")
def scenario_reset() -> dict[str, Any]:
    """把迁移域数据重置为题目 canonical 场景（测试与演示用，幂等）。"""
    return migration_service.reset_scenario()


# ── 标准效期迁移单 ─────────────────────────────────────────────────


@router.get("")
@router.get("/orders")
def list_orders() -> dict[str, Any]:
    orders = migration_service.list_orders()
    return {"ok": True, "items": orders, "orders": orders,
            "total": len(orders), "page": 1, "size": max(200, len(orders))}


@router.post("")
@router.post("/orders")
def create_order(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return migration_service.create_order(payload)
    except MigrationError as exc:
        return _business_error(exc)


@router.get("/orders/{order_ref}")
def get_order(order_ref: str) -> dict[str, Any]:
    try:
        return migration_service.order_detail(order_ref)
    except MigrationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/orders/{order_ref}/switch")
def switch_order(
    order_ref: str,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    try:
        return migration_service.switch_order(
            order_ref,
            to=payload.get("to", payload.get("target", "new")),
            at=payload.get("at") or payload.get("切换时间"),
            actor=payload.get("actor") or payload.get("操作人"),
            note=payload.get("note") or payload.get("备注"),
        )
    except MigrationError as exc:
        return _business_error(exc)


@router.post("/orders/{order_ref}/rollback")
def rollback_order(
    order_ref: str,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    try:
        return migration_service.rollback_order(
            order_ref,
            reason=payload.get("reason") or payload.get("回滚原因"),
            trigger_ref=payload.get("trigger_ref") or payload.get("触发件"),
            at=payload.get("at") or payload.get("回滚时间"),
            actor=payload.get("actor") or payload.get("操作人"),
        )
    except MigrationError as exc:
        return _business_error(exc)


# ── 标准版本三段日期（公告 / 实施 / 废止）───────────────────────────


@router.get("/versions")
def list_versions(
    family: str | None = Query(default=None),
    code: str | None = Query(default=None),
) -> dict[str, Any]:
    if code:
        version = migration_service.get_version(code)
        if version is None:
            raise HTTPException(status_code=404, detail=f"标准版本 {code} 不存在")
        return {"ok": True, "item": version, "items": [version], "total": 1}
    versions = migration_service.list_versions(family)
    return {"ok": True, "items": versions, "versions": versions, "total": len(versions)}


@router.post("/versions")
def register_version(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return {"ok": True, "item": migration_service.register_version(payload)}
    except MigrationError as exc:
        return _business_error(exc)


@router.get("/versions/{code:path}")
def get_version(code: str) -> dict[str, Any]:
    version = migration_service.get_version(code)
    if version is None:
        raise HTTPException(status_code=404, detail=f"标准版本 {code} 不存在")
    return {"ok": True, "item": version}


@router.get("/legacy-standards")
def legacy_standards(as_of: str | None = Query(default=None)) -> dict[str, Any]:
    """把 standard_reg 存量标准记录迁移为效期窗口视图（旧证据兼容）。"""
    return migration_service.legacy_standard_migration(as_of)


# ── 一场考核的效期核对 ─────────────────────────────────────────────


@router.get("/verify")
def verify_session(
    training_id: int | None = Query(default=None),
    date: str | None = Query(default=None),
    assessed_on: str | None = Query(default=None),
    order_no: str | None = Query(default=None),
    family: str | None = Query(default=None),
    read_path: str | None = Query(default=None),
) -> dict[str, Any]:
    try:
        return migration_service.verify(
            training_id=training_id, date=date or assessed_on,
            order_no=order_no, family=family, read_path=read_path)
    except MigrationError as exc:
        return _business_error(exc)


@router.post("/sessions/assess")
def complete_assessment(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        training_id = payload.get("training_id") or payload.get("培训记录id")
        if training_id in (None, ""):
            raise MigrationError("缺少 training_id（技艺培训记录 id）")
        return {"ok": True, **migration_service.complete_assessment(
            int(training_id),
            assessed_on=payload.get("assessed_on") or payload.get("考核完成日期"),
            score=payload.get("score") or payload.get("考核结果"),
            result=payload.get("result"),
            actor=payload.get("actor") or "技艺培训考核页")}
    except MigrationError as exc:
        return _business_error(exc)


@router.post("/sessions/retrain")
def arrange_retrain(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        training_id = payload.get("training_id") or payload.get("培训记录id")
        if training_id in (None, ""):
            raise MigrationError("缺少 training_id（技艺培训记录 id）")
        return migration_service.arrange_retrain(
            int(training_id),
            clause=payload.get("clause") or payload.get("待补训条款"),
            reason=payload.get("reason") or payload.get("补训原因"),
            actor=payload.get("actor") or "技艺培训补训安排")
    except MigrationError as exc:
        return _business_error(exc)


@router.get("/retrains")
def list_retrains() -> dict[str, Any]:
    tasks = migration_service.list_retrains()
    return {"ok": True, "items": tasks, "total": len(tasks)}


# ── 培训回执（按关联版本查回）──────────────────────────────────────


@router.get("/receipts")
def list_receipts(
    version_code: str | None = Query(default=None),
    training_id: int | None = Query(default=None),
    order_no: str | None = Query(default=None),
    receipt_no: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
) -> dict[str, Any]:
    return migration_service.list_receipts(
        version_code=version_code, training_id=training_id, order_no=order_no,
        receipt_no=receipt_no, keyword=keyword)


@router.get("/receipts/{receipt_no}")
def get_receipt(receipt_no: str) -> dict[str, Any]:
    receipt = migration_service.get_receipt(receipt_no)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"培训回执 {receipt_no} 不存在")
    return {"ok": True, "item": receipt}


# ── 切换/回滚台账 ──────────────────────────────────────────────────


@router.get("/events")
def list_events(
    order_no: str | None = Query(default=None),
    type: str | None = Query(default=None),
) -> dict[str, Any]:
    events = migration_service.list_events(order_no=order_no, event_type=type)
    return {"ok": True, "items": events, "total": len(events)}


# ── 废止材料（人工确认，回滚后保留）────────────────────────────────


@router.get("/repeal-materials")
def list_materials(confirm_status: str | None = Query(default=None)) -> dict[str, Any]:
    materials = migration_service.list_materials(confirm_status)
    return {"ok": True, "items": materials, "total": len(materials)}


@router.post("/repeal-materials/{material_id}/confirm")
def confirm_material(
    material_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    try:
        material = migration_service.confirm_material(
            material_id,
            confirmer=payload.get("confirmer") or payload.get("确认人") or "",
            note=payload.get("note") or payload.get("确认意见"))
        return {"ok": True, "message": f"废止材料 {material['material_no']} 已人工确认", "item": material}
    except MigrationError as exc:
        return _business_error(exc)


# ── 回滚后证据找回 ─────────────────────────────────────────────────


@router.get("/evidence/recover")
def evidence_recover(order_no: str | None = Query(default=None)) -> dict[str, Any]:
    return migration_service.recover_bundle(order_no)


# ── 晚到成绩请求入库（触发回滚的入口）─────────────────────────────


@router.post("/scores/ingest")
def ingest_score(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return migration_service.ingest_score(payload)
    except MigrationError as exc:
        return _business_error(exc)


# ── 资源风格兼容别名：/{order_ref} 详情与 /{order_ref}/actions ────
# 放在所有静态/多段路由之后，避免抢匹配 /scenario、/orders、/receipts 等固定路径。


@router.get("/{order_ref}")
def get_order_alias(order_ref: str) -> dict[str, Any]:
    try:
        return migration_service.order_detail(order_ref)
    except MigrationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{order_ref}/actions")
def order_actions(order_ref: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    action = str(payload.get("action") or "").strip()
    try:
        if action in ("切换", "切换新版", "切换新版读取路径", "切换到新版", "switch", "switch_new"):
            return migration_service.switch_order(
                order_ref, to="new",
                actor=payload.get("actor") or payload.get("操作人"),
                note=payload.get("remark") or payload.get("note"))
        if action in ("回滚", "切换回滚", "执行回滚", "rollback"):
            return migration_service.rollback_order(
                order_ref, reason=payload.get("remark") or payload.get("reason"),
                trigger_ref=payload.get("trigger_ref"),
                actor=payload.get("actor") or payload.get("操作人"))
        return _business_error(MigrationError(
            f"动作「{action}」不属于标准效期迁移单可执行范围（支持：切换新版读取路径 / 回滚）"))
    except MigrationError as exc:
        return _business_error(exc)
