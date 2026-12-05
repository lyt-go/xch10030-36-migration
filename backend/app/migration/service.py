"""标准效期迁移工作流：迁移单、读取路径切换/回滚、成绩入库守卫、回执与补训。

所有业务判断都调用 ``app.migration.validity`` 的纯规则；本层负责持久化与
状态流转。回滚的边界被严格限制为“迁移单读路径 + 事件台账”，回执、收件
考核与经人确认的废止材料一律不删不改，可按原提交/关联版本查回。
"""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from app.migration import scenario as canon
from app.migration.repository import MigrationRepository, now_text, repository
from app.migration.validity import VersionWindow, parse_day, verify_session
from app.store import store


class MigrationError(ValueError):
    """迁移业务校验失败（路由层转成 ok=False 的业务回执）。"""


def _compact_ts() -> str:
    return datetime.now().strftime("%Y%m%d%H%M%S")


def _short() -> str:
    return uuid.uuid4().hex[:6].upper()


class MigrationService:
    def __init__(self, repo: MigrationRepository | None = None) -> None:
        self.repo = repo or repository

    @contextmanager
    def _tx(self) -> Iterator[Any]:
        conn = self.repo.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ── 版本与迁移单查询 ───────────────────────────────────────────
    def list_versions(self, family: str | None = None) -> list[dict[str, Any]]:
        where, params = ("family_code=?", (family,)) if family else ("", ())
        return self.repo.fetch_all("std_version", where, params, order_by="effective_date, id")

    def version_windows(self, family: str | None = None) -> list[VersionWindow]:
        return [VersionWindow.from_row(row) for row in self.list_versions(family)]

    def get_version(self, code: str) -> dict[str, Any] | None:
        return self.repo.fetch_one("std_version", "version_code=?", (code,))

    def list_orders(self) -> list[dict[str, Any]]:
        return self.repo.fetch_all("migration_order", order_by="id")

    def get_order(self, ref: int | str) -> dict[str, Any] | None:
        if isinstance(ref, int) or str(ref).isdigit():
            return self.repo.fetch_one("migration_order", "id=?", (int(ref),))
        return self.repo.fetch_one("migration_order", "order_no=?", (str(ref),))

    def _require_order(self, ref: int | str | None) -> dict[str, Any]:
        if ref is None or str(ref).strip() == "":
            orders = self.list_orders()
            if not orders:
                raise MigrationError("尚无标准效期迁移单，请先创建迁移单")
            return orders[0]
        order = self.get_order(ref)
        if order is None:
            raise MigrationError(f"标准效期迁移单 {ref} 不存在")
        return order

    def order_detail(self, ref: int | str = canon.ORDER_NO) -> dict[str, Any]:
        order = self._require_order(ref)
        versions = self.list_versions(order.get("family_code") or None)
        receipts = self.repo.fetch_all(
            "training_receipt", "order_no=?", (order["order_no"],), order_by="assessed_on, id")
        materials = self.repo.fetch_all(
            "repeal_material", "order_no=?", (order["order_no"],), order_by="id")
        events = self.repo.fetch_all(
            "migration_event", "order_no=?", (order["order_no"],), order_by="at, id")
        retrains = self.repo.fetch_all(
            "retrain_task", "order_no=?", (order["order_no"],), order_by="id")

        # 按迁移单公告/实施日把关联回执的考核场次归入三段培训。
        windows = [VersionWindow.from_row(v) for v in versions]
        segments: dict[str, list[dict[str, Any]]] = {}
        for receipt in receipts:
            verdict = verify_session(
                windows, assessed_on=receipt.get("assessed_on") or "",
                family_code=order.get("family_code"), order_no=order["order_no"],
                order_announce_date=order.get("switch_policy", {}).get("announce_milestone"),
                order_effective_date=order.get("switch_policy", {}).get("effective_milestone"),
            )
            seg = verdict["segment"] or "未分段"
            segments.setdefault(seg, []).append({
                "receipt_no": receipt["receipt_no"],
                "training_id": receipt.get("training_id"),
                "session_title": receipt.get("session_title"),
                "assessed_on": receipt.get("assessed_on"),
                "adopted_version_code": receipt.get("adopted_version_code"),
                "new_clauses_required": verdict["new_clauses_required"],
                "verdict": verdict["verdict"],
            })

        return {
            "ok": True,
            "order": order,
            "versions": versions,
            "training_segments": [
                {"segment": name, "sessions": items} for name, items in segments.items()
            ],
            "receipts": receipts,
            "repeal_materials": materials,
            "events": events,
            "retrain_tasks": retrains,
            "counts": {
                "versions": len(versions),
                "receipts": len(receipts),
                "materials": len(materials),
                "confirmed_materials": sum(1 for m in materials if m.get("confirm_status") == "已确认"),
                "events": len(events),
                "retrain_tasks": len(retrains),
            },
        }

    # ── 效期核对 ───────────────────────────────────────────────────
    def resolve_training_date(self, training_id: int | None,
                              explicit: str | None = None) -> tuple[str | None, dict[str, Any] | None]:
        if explicit:
            return explicit, None
        if training_id is None:
            return None, None
        row = store.find("skill_training", int(training_id))
        if row is None:
            raise MigrationError(f"技艺培训记录 {training_id} 不存在")
        day = row.get("考核完成日期") or row.get("培训日期") or None
        return (str(day) if day else None), row

    def resolve_order_for_training(self, row: dict[str, Any] | None,
                                   order_ref: str | None = None) -> dict[str, Any]:
        if order_ref:
            return self._require_order(order_ref)
        if row and str(row.get("迁移单编号") or "").strip():
            return self._require_order(str(row["迁移单编号"]).strip())
        if row and str(row.get("采用标准版本") or "").strip():
            code = str(row["采用标准版本"]).strip()
            version = self.get_version(code)
            if version:
                orders = [o for o in self.list_orders()
                          if o.get("family_code") == version.get("family_code")]
                if orders:
                    return orders[0]
        orders = self.list_orders()
        if not orders:
            raise MigrationError("未找到可用于核对的标准效期迁移单")
        return orders[0]

    def verify(self, *, training_id: int | None = None, date: str | None = None,
               order_no: str | None = None, family: str | None = None,
               read_path: str | None = None) -> dict[str, Any]:
        assessed_on, training_row = self.resolve_training_date(training_id, date)
        if not assessed_on:
            raise MigrationError("缺少考核完成日期（date 或培训记录的考核完成日期/培训日期）")
        order = self.resolve_order_for_training(training_row, order_no)
        fam = family or order.get("family_code")
        windows = self.version_windows(fam)
        policy = order.get("switch_policy") or {}
        verdict = verify_session(
            windows,
            assessed_on=assessed_on,
            family_code=fam,
            order_no=order.get("order_no"),
            order_announce_date=policy.get("announce_milestone"),
            order_effective_date=policy.get("effective_milestone"),
            current_read_path=read_path or order.get("read_path"),
        )
        verdict["training"] = self._training_brief(training_row) if training_row else None
        verdict["order"] = {"order_no": order.get("order_no"), "status": order.get("status"),
                            "read_path": order.get("read_path")}
        return verdict

    @staticmethod
    def _training_brief(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": row.get("id"),
            "培训主题": row.get("培训主题"),
            "培训对象": row.get("培训对象"),
            "status": row.get("status"),
            "考核结果": row.get("考核结果"),
            "培训日期": row.get("培训日期"),
            "考核完成日期": row.get("考核完成日期"),
            "提交日期": row.get("提交日期"),
            "回执编号": row.get("回执编号"),
            "采用标准版本": row.get("采用标准版本"),
            "迁移单编号": row.get("迁移单编号"),
        }

    # ── 回执查询（按关联版本查回）──────────────────────────────────
    def list_receipts(self, *, version_code: str | None = None, training_id: int | None = None,
                       order_no: str | None = None, receipt_no: str | None = None,
                       keyword: str | None = None) -> dict[str, Any]:
        where, params = [], []
        if version_code:
            where.append("adopted_version_code=?")
            params.append(version_code)
        if training_id is not None:
            where.append("training_id=?")
            params.append(int(training_id))
        if order_no:
            where.append("order_no=?")
            params.append(order_no)
        if receipt_no:
            where.append("receipt_no=?")
            params.append(receipt_no)
        if keyword:
            where.append("(receipt_no LIKE ? OR session_title LIKE ? OR team LIKE ?)")
            like = f"%{keyword}%"
            params.extend([like, like, like])
        rows = self.repo.fetch_all(
            "training_receipt", " AND ".join(where), tuple(params),
            order_by="assessed_on DESC, id DESC")
        return {"items": rows, "total": len(rows)}

    def get_receipt(self, receipt_no: str) -> dict[str, Any] | None:
        return self.repo.fetch_one("training_receipt", "receipt_no=?", (receipt_no,))

    # ── 事件台账 / 废止材料 / 证据找回 ─────────────────────────────
    def list_events(self, order_no: str | None = None, event_type: str | None = None) -> list[dict[str, Any]]:
        where, params = [], []
        if order_no:
            where.append("order_no=?")
            params.append(order_no)
        if event_type:
            where.append("type=?")
            params.append(event_type)
        return self.repo.fetch_all("migration_event", " AND ".join(where), tuple(params),
                                   order_by="at, id")

    def list_materials(self, confirm_status: str | None = None) -> list[dict[str, Any]]:
        where, params = ("confirm_status=?", (confirm_status,)) if confirm_status else ("", ())
        return self.repo.fetch_all("repeal_material", where, params, order_by="id")

    def confirm_material(self, material_id: int, confirmer: str, note: str | None = None) -> dict[str, Any]:
        material = self.repo.fetch_one("repeal_material", "id=?", (material_id,))
        if material is None:
            raise MigrationError(f"废止材料 {material_id} 不存在")
        if not str(confirmer or "").strip():
            raise MigrationError("人工确认必须填写确认人")
        confirmed_at = now_text()
        self.repo.update("repeal_material", material_id, {
            "confirm_status": "已确认", "confirmer": confirmer.strip(),
            "confirmed_at": confirmed_at, "confirm_note": note or material.get("confirm_note") or "",
        })
        self._append_event({
            "order_no": material.get("order_no"), "type": "REPEAL_CONFIRMED", "at": confirmed_at,
            "actor": confirmer.strip(), "reason": f"人工确认废止材料 {material.get('material_no')}",
            "ref_type": "repeal_material", "ref_no": material.get("material_no"),
            "detail": {"confirmer": confirmer.strip(), "version_code": material.get("version_code"),
                       "note": note or ""},
        })
        return self.repo.fetch_one("repeal_material", "id=?", (material_id,))  # type: ignore[return-value]

    def recover_bundle(self, order_ref: str | None = None) -> dict[str, Any]:
        """回滚后按原提交找回的证据包：切换时已收件考核 + 经人确认的废止材料。"""
        order = self._require_order(order_ref or canon.ORDER_NO)
        order_no = order["order_no"]
        receipts = self.repo.fetch_all("training_receipt", "order_no=?", (order_no,),
                                       order_by="received_at, id")
        materials = self.repo.fetch_all("repeal_material", "order_no=?", (order_no,), order_by="id")
        confirmed = [m for m in materials if m.get("confirm_status") == "已确认"]
        rollbacks = [e for e in self.list_events(order_no, "ROLLBACK")]
        switch_events = [e for e in self.list_events(order_no, "SWITCH")]

        def submission_intact(receipt: dict[str, Any]) -> bool:
            sub = receipt.get("original_submission") or {}
            return bool(sub.get("request_no") and receipt.get("receipt_no"))

        checks = [
            {
                "check": "切换时已收件的考核回执在回滚后仍可按原提交找回",
                "pass": all(submission_intact(r) for r in receipts) and len(receipts) > 0,
                "count": len(receipts),
                "ref_nos": [r["receipt_no"] for r in receipts],
            },
            {
                "check": "经人确认的废止材料在回滚后仍保留确认人与原提交",
                "pass": all(m.get("confirmer") and m.get("original_submission") for m in confirmed)
                        and len(confirmed) > 0,
                "count": len(confirmed),
                "ref_nos": [m["material_no"] for m in confirmed],
            },
            {
                "check": "回滚事件只改读取路径，未删除证据",
                "pass": len(rollbacks) >= 1 and order.get("read_path") == "legacy",
                "count": len(rollbacks),
                "ref_nos": [e.get("event_no") for e in rollbacks],
            },
            {
                "check": "回执可按关联标准版本查回",
                "pass": bool(self.list_receipts(version_code=canon.OLD_CODE, order_no=order_no)["total"] >= 2
                             and self.list_receipts(version_code=canon.NEW_CODE, order_no=order_no)["total"] >= 1),
                "count": len(receipts),
                "ref_nos": sorted({r.get("adopted_version_code") for r in receipts}),
            },
        ]
        return {
            "ok": True,
            "order_no": order_no,
            "current_read_path": order.get("read_path"),
            "switch_events": switch_events,
            "rollback_events": rollbacks,
            "received_assessments": receipts,
            "confirmed_repeal_materials": confirmed,
            "all_checks_pass": all(c["pass"] for c in checks),
            "checks": checks,
        }

    # ── 迁移单 / 版本登记 ──────────────────────────────────────────
    def create_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        values = payload.get("values") if isinstance(payload.get("values"), dict) else payload
        order_no = str(values.get("order_no") or f"SVM-{datetime.now().strftime('%Y%m%d')}-{_short()}")
        if self.get_order(order_no):
            raise MigrationError(f"迁移单编号 {order_no} 已存在")
        policy = values.get("switch_policy") or {
            "announce_milestone": values.get("announce_date") or values.get("公告日期"),
            "effective_milestone": values.get("effective_date") or values.get("实施日期"),
            "announce_switch_offset_days": int(values.get("announce_offset_days", 0) or 0),
            "effective_cutover_offset_days": int(values.get("effective_offset_days", 0) or 0),
        }
        order_data = {
            "order_no": order_no,
            "title": values.get("title") or values.get("迁移单名称") or "标准效期迁移单",
            "family_code": values.get("family_code") or values.get("标准族") or "",
            "old_version_code": values.get("old_version_code") or values.get("旧版本") or "",
            "new_version_code": values.get("new_version_code") or values.get("新版本") or "",
            "status": "草稿",
            "read_path": values.get("read_path") or "legacy",
            "switch_policy": policy,
            "created_at": now_text(),
            "updated_at": now_text(),
            "created_by": values.get("created_by") or values.get("经办人") or "迁移管理员",
            "note": values.get("note") or values.get("备注说明") or "",
        }
        with self._tx() as conn:
            order_id = self.repo.insert("migration_order", order_data, conn=conn)
            self._append_event({
                "order_no": order_no, "type": "ORDER_CREATED", "at": now_text(),
                "actor": order_data["created_by"], "reason": f"创建标准效期迁移单 {order_no}",
                "ref_type": "migration_order", "ref_no": order_no,
                "detail": {"family": order_data["family_code"]},
            }, conn=conn)
            for version in values.get("versions", []) or []:
                self._insert_version(version, conn=conn)
        return self.order_detail(order_id)  # type: ignore[arg-type]

    def register_version(self, payload: dict[str, Any]) -> dict[str, Any]:
        values = payload.get("values") if isinstance(payload.get("values"), dict) else payload
        code = str(values.get("version_code") or values.get("标准编号") or "").strip()
        if not code:
            raise MigrationError("缺少标准版本编号 version_code/标准编号")
        if self.get_version(code):
            raise MigrationError(f"标准版本 {code} 已存在")
        data = {
            "version_code": code,
            "family_code": values.get("family_code") or values.get("标准族") or code.split("-")[0],
            "name": values.get("name") or values.get("标准名称") or code,
            "version_label": values.get("version_label") or values.get("版本标签") or "",
            "publisher": values.get("publisher") or values.get("发布机构") or "",
            "publish_date": values.get("publish_date") or values.get("公告日期"),
            "museum_notice_date": values.get("museum_notice_date") or values.get("馆内公告日期"),
            "effective_date": values.get("effective_date") or values.get("实施日期"),
            "repeal_date": values.get("repeal_date") or values.get("废止日期"),
            "replaces": values.get("replaces") or values.get("替代版本") or "",
            "clauses": values.get("clauses") or [],
        }
        version_id = self.repo.insert("std_version", data)
        return self.get_version(code)  # type: ignore[return-value]

    def _insert_version(self, data: dict[str, Any], conn: Any = None) -> int:
        return self.repo.insert("std_version", data, conn=conn)

    # ── 读取路径切换 / 回滚 ────────────────────────────────────────
    def switch_order(self, ref: int | str, *, to: str = "new", at: str | None = None,
                     actor: str | None = None, note: str | None = None) -> dict[str, Any]:
        order = self._require_order(ref)
        target = "new" if str(to).lower() in ("new", "新版", "new_path") else "legacy"
        event_at = at or now_text()
        actor = actor or "迁移管理员"
        current = order.get("read_path") or "legacy"
        if current == target:
            return {"ok": True, "duplicate": True, "order": order,
                    "message": f"迁移单 {order['order_no']} 读取路径已是 {target}，无需重复切换"}
        with self._tx() as conn:
            self.repo.update("migration_order", order["id"], {
                "read_path": target,
                "status": "已切换新版" if target == "new" else "已回滚",
                "updated_at": event_at,
            }, conn=conn)
            self._append_event({
                "order_no": order["order_no"], "type": "SWITCH", "at": event_at,
                "actor": actor, "from_path": current, "to_path": target,
                "reason": note or f"按迁移单切换读取路径：{current} → {target}",
                "ref_type": "migration_order", "ref_no": order["order_no"],
                "detail": {"note": note or ""},
            }, conn=conn)
        return {"ok": True, "duplicate": False, "order": self.get_order(order["id"]),
                "event": self.list_events(order["order_no"], "SWITCH")[-1],
                "message": f"已将 {order['order_no']} 的读取路径从 {current} 切换到 {target}"}

    def rollback_order(self, ref: int | str, *, reason: str | None = None,
                       trigger_ref: str | None = None, at: str | None = None,
                       actor: str | None = None) -> dict[str, Any]:
        order = self._require_order(ref)
        event_at = at or now_text()
        actor = actor or "迁移守卫（人工确认）"
        current = order.get("read_path") or "legacy"
        already = current == "legacy"
        with self._tx() as conn:
            if not already:
                self.repo.update("migration_order", order["id"], {
                    "read_path": "legacy", "status": "已回滚", "updated_at": event_at,
                }, conn=conn)
            self._append_event({
                "order_no": order["order_no"], "type": "ROLLBACK", "at": event_at,
                "actor": actor, "from_path": current, "to_path": "legacy",
                "reason": reason or f"切换回滚（触发件：{trigger_ref or '人工'}）；证据按原提交保留",
                "ref_type": "score_request" if trigger_ref else "migration_order",
                "ref_no": trigger_ref or order["order_no"],
                "detail": {"trigger": trigger_ref or "manual", "reason": reason or "",
                           "preserved": ["training_receipt", "repeal_material"]},
            }, conn=conn)
        bundle = self.recover_bundle(order["order_no"])
        return {
            "ok": True,
            "already_rolled_back": already,
            "order": self.get_order(order["id"]),
            "rollback_event": self.list_events(order["order_no"], "ROLLBACK")[-1],
            "evidence_preserved": {
                "receipts": len(bundle["received_assessments"]),
                "confirmed_materials": len(bundle["confirmed_repeal_materials"]),
                "all_checks_pass": bundle["all_checks_pass"],
                "checks": bundle["checks"],
            },
            "message": "读取路径已回滚到旧版；切换时已收件考核与人工确认废止材料均按原提交保留",
        }

    # ── 晚到成绩入库（核心守卫）─────────────────────────────────────
    def ingest_score(self, payload: dict[str, Any]) -> dict[str, Any]:
        values = payload.get("values") if isinstance(payload.get("values"), dict) else payload
        request_no = str(values.get("request_no") or values.get("成绩请求编号")
                         or f"SCORE-{_compact_ts()}-{_short()}")
        existing = self.repo.fetch_one("score_ingestion", "request_no=?", (request_no,))
        if existing:
            order = self._require_order(existing.get("order_no"))
            receipt = self.get_receipt(existing.get("receipt_no") or "")
            verdict = verify_session(
                self.version_windows(order.get("family_code")),
                assessed_on=existing.get("assessed_on") or "",
                family_code=order.get("family_code"),
                order_no=order.get("order_no"),
                order_announce_date=(order.get("switch_policy") or {}).get("announce_milestone"),
                order_effective_date=(order.get("switch_policy") or {}).get("effective_milestone"),
                current_read_path=order.get("read_path"),
            )
            return {"ok": True, "duplicate": True,
                    "message": f"成绩请求 {request_no} 已入库，按原提交记录与关联版本找回",
                    "ingestion": existing, "receipt": receipt, "verdict": verdict,
                    "rollback": None}

        training_id = values.get("training_id")
        training_row = None
        if training_id not in (None, ""):
            training_row = store.find("skill_training", int(training_id))
            if training_row is None:
                raise MigrationError(f"技艺培训记录 {training_id} 不存在")
        assessed_on = values.get("assessed_on") or values.get("考核完成日期") or (
            (training_row or {}).get("考核完成日期") or (training_row or {}).get("培训日期"))
        if not parse_day(assessed_on):
            raise MigrationError("成绩入库缺少考核完成日期 assessed_on")

        order = self.resolve_order_for_training(training_row, values.get("order_no"))
        policy = order.get("switch_policy") or {}
        verdict = verify_session(
            self.version_windows(order.get("family_code")),
            assessed_on=assessed_on, family_code=order.get("family_code"),
            order_no=order["order_no"],
            order_announce_date=policy.get("announce_milestone"),
            order_effective_date=policy.get("effective_milestone"),
            current_read_path=order.get("read_path"),
        )

        submitted_at = values.get("submitted_at") or values.get("提交日期") or now_text()
        received_at = values.get("received_at") or submitted_at
        score = values.get("score") or (training_row or {}).get("考核结果") or ""
        result = values.get("result") or ""
        team = values.get("team") or (training_row or {}).get("培训对象") or ""
        actor = values.get("actor") or "成绩入库守卫"

        rollback_info: dict[str, Any] | None = None
        receipt_no = f"REC-{parse_day(assessed_on).strftime('%Y%m%d') if parse_day(assessed_on) else _compact_ts()}-{_short()}"
        receipt_data = self._receipt_from_verdict(
            receipt_no=receipt_no, verdict=verdict, order=order,
            training_id=int(training_id) if training_id not in (None, "") else None,
            session_title=(training_row or {}).get("培训主题") or values.get("session_title") or "晚到成绩场次",
            team=team, assessed_on=str(assessed_on)[:10],
            submitted_at=str(submitted_at), received_at=str(received_at),
            score=str(score), result=result,
            original_submission={
                "request_no": request_no,
                "channel": values.get("channel") or "成绩入库接口",
                "submitter": values.get("submitter") or (training_row or {}).get("培训讲师") or "",
                "submitted_at": str(submitted_at),
                "late_days": values.get("late_days"),
                "raw": values.get("raw") or {k: v for k, v in values.items()
                                             if k not in ("request_no", "assessed_on")},
            },
            read_path_at_issue=order.get("read_path"),
        )

        with self._tx() as conn:
            triggered = bool(verdict.get("rollback_guard"))
            if triggered:
                self.repo.update("migration_order", order["id"], {
                    "read_path": "legacy", "status": "已回滚", "updated_at": now_text(),
                }, conn=conn)
                rb_event_no = f"EV-RB-{_compact_ts()}-{_short()}"
                self._append_event({
                    "event_no": rb_event_no, "order_no": order["order_no"], "type": "ROLLBACK",
                    "at": now_text(), "actor": "迁移守卫（自动）",
                    "from_path": "new", "to_path": "legacy",
                    "reason": f"晚到成绩 {request_no} 入库触发回滚：{verdict['path_mismatch']['reason'] if verdict.get('path_mismatch') else '读路径与实际适用版本不一致'}",
                    "ref_type": "score_request", "ref_no": request_no,
                    "detail": {"trigger": "late_score_ingest", "resolved_version": verdict.get("adopted_version_code"),
                               "assessed_on": str(assessed_on)[:10]},
                }, conn=conn)
                rollback_info = {"triggered": True, "event_no": rb_event_no,
                                 "from_path": "new", "to_path": "legacy",
                                 "reason": "晚到成绩请求入库触发读路径回滚"}
            self._append_event({
                "order_no": order["order_no"], "type": "LATE_SCORE_INGEST", "at": now_text(),
                "actor": actor, "from_path": order.get("read_path"),
                "to_path": order.get("read_path") if not triggered else "legacy",
                "reason": f"成绩请求 {request_no} 入库（考核完成日 {str(assessed_on)[:10]}）",
                "ref_type": "score_request", "ref_no": request_no,
                "detail": {"resolved_version": verdict.get("adopted_version_code"),
                           "rollback_triggered": triggered},
            }, conn=conn)
            self.repo.insert("training_receipt", receipt_data, conn=conn)
            ingestion_id = self.repo.insert("score_ingestion", {
                "request_no": request_no, "order_no": order["order_no"],
                "training_id": receipt_data["training_id"], "team": team,
                "assessed_on": str(assessed_on)[:10], "submitted_at": str(submitted_at),
                "received_at": str(received_at), "score": str(score), "result": result,
                "payload": values.get("raw") or values,
                "resolved_version_code": verdict.get("adopted_version_code") or "",
                "rollback_triggered": 1 if triggered else 0,
                "receipt_no": receipt_no, "ingested_at": now_text(),
            }, conn=conn)
            self._append_event({
                "order_no": order["order_no"], "type": "RECEIPT_ISSUED", "at": now_text(),
                "actor": "迁移服务", "reason": f"按实际采用且确已生效的版本归档回执 {receipt_no}",
                "ref_type": "receipt", "ref_no": receipt_no,
                "detail": {"adopted_version": verdict.get("adopted_version_code")},
            }, conn=conn)

        receipt = self.get_receipt(receipt_no)
        ingestion = self.repo.fetch_one("score_ingestion", "id=?", (ingestion_id,))
        if training_row is not None:
            self._link_training(training_row["id"], receipt, verdict, order)

        message = f"成绩请求 {request_no} 已入库，核对适用版本 {verdict.get('adopted_version_code')}"
        if triggered:
            message += "；检测到新读取路径会误套未生效新条款，已自动回滚读取路径并按历史生效版本出回执"
        return {"ok": True, "duplicate": False, "message": message,
                "ingestion": ingestion, "receipt": receipt, "verdict": verdict,
                "rollback": rollback_info}

    # ── 技艺培训：完成考核 / 安排补训（工作台动作复用）──────────────
    def complete_assessment(self, training_id: int, *, assessed_on: str | None = None,
                            score: str | None = None, result: str | None = None,
                            actor: str = "技艺培训考核页") -> dict[str, Any]:
        row = store.find("skill_training", int(training_id))
        if row is None:
            raise MigrationError(f"培训记录 {training_id} 不存在或已归档")
        order = self.resolve_order_for_training(row)
        day = assessed_on or row.get("考核完成日期") or row.get("培训日期")
        if not parse_day(day):
            raise MigrationError("该培训场次缺少考核完成日期，无法核对标准效期")
        verdict = verify_session(
            self.version_windows(order.get("family_code")), assessed_on=day,
            family_code=order.get("family_code"), order_no=order["order_no"],
            order_announce_date=(order.get("switch_policy") or {}).get("announce_milestone"),
            order_effective_date=(order.get("switch_policy") or {}).get("effective_milestone"),
            current_read_path=order.get("read_path"))

        existing_no = row.get("回执编号")
        existing_receipt = self.get_receipt(str(existing_no)) if existing_no else None
        if existing_receipt is not None:
            entry = self._persist_training_verdict(
                training_id, existing_receipt, verdict, order,
                score=score, result=result, complete_status=True)
            return {"message": f"回执 {existing_no} 已存在，按关联版本 {existing_receipt.get('adopted_version_code')} 查回",
                    "entry": entry,
                    "receipt": existing_receipt, "verdict": verdict, "reused": True}

        request_no = str(row.get("成绩请求编号") or f"SCORE-TR{training_id}-{_compact_ts()}")
        receipt_no = f"REC-TR{training_id}-{parse_day(day).strftime('%Y%m%d')}"
        if self.get_receipt(receipt_no):
            receipt_no = f"{receipt_no}-{_short()}"
        submitted_at = row.get("提交日期") or now_text()
        receipt_data = self._receipt_from_verdict(
            receipt_no=receipt_no, verdict=verdict, order=order,
            training_id=int(training_id), session_title=row.get("培训主题") or "",
            team=row.get("培训对象") or "", assessed_on=str(day)[:10],
            submitted_at=str(submitted_at), received_at=str(submitted_at),
            score=score or str(row.get("考核结果") or ""), result=result or "通过",
            original_submission={
                "request_no": request_no,
                "channel": "技艺培训考核页",
                "submitter": row.get("培训讲师") or actor,
                "submitted_at": str(submitted_at),
                "source_row": "skill_training",
            },
            read_path_at_issue=order.get("read_path"))
        with self._tx() as conn:
            self.repo.insert("training_receipt", receipt_data, conn=conn)
            self._append_event({
                "order_no": order["order_no"], "type": "RECEIPT_ISSUED", "at": now_text(),
                "actor": actor, "reason": f"技艺培训 id={training_id} 完成考核，迁移单核对后归档回执 {receipt_no}",
                "ref_type": "receipt", "ref_no": receipt_no,
                "detail": {"training_id": training_id,
                           "adopted_version": verdict.get("adopted_version_code"),
                           "new_clauses_required": verdict.get("new_clauses_required")},
            }, conn=conn)
        receipt = self.get_receipt(receipt_no)
        entry = self._persist_training_verdict(
            training_id, receipt, verdict, order,
            score=score, result=result, complete_status=True)
        return {"message": f"已按迁移单核对该场考核，采用确已生效的 {verdict.get('adopted_version_code')} 并归档回执 {receipt_no}",
                "entry": entry,
                "receipt": receipt, "verdict": verdict, "reused": False}

    def arrange_retrain(self, training_id: int, *, clause: str | None = None,
                        reason: str | None = None, actor: str = "技艺培训补训安排") -> dict[str, Any]:
        row = store.find("skill_training", int(training_id))
        if row is None:
            raise MigrationError(f"培训记录 {training_id} 不存在或已归档")
        order = self.resolve_order_for_training(row)
        linked_no = row.get("关联回执编号") or row.get("回执编号")
        linked_receipt = self.get_receipt(str(linked_no)) if linked_no else None
        day = (linked_receipt or {}).get("assessed_on") or row.get("考核完成日期") or row.get("培训日期")
        verdict = verify_session(
            self.version_windows(order.get("family_code")), assessed_on=day or "",
            family_code=order.get("family_code"), order_no=order["order_no"],
            order_announce_date=(order.get("switch_policy") or {}).get("announce_milestone"),
            order_effective_date=(order.get("switch_policy") or {}).get("effective_milestone"),
            current_read_path=order.get("read_path")) if parse_day(day) else None
        adopted_code = (linked_receipt or {}).get("adopted_version_code") or \
            (verdict or {}).get("adopted_version_code") or row.get("采用标准版本") or ""
        clause_text = clause or row.get("待补训条款") or ""
        task = self.repo.fetch_one("retrain_task", "training_id=? AND status='待补训'", (int(training_id),))
        created = False
        if task is None:
            task_no = f"RT-{datetime.now().strftime('%Y')}-{_short()}"
            task_id = self.repo.insert("retrain_task", {
                "task_no": task_no, "training_id": int(training_id), "order_no": order["order_no"],
                "receipt_no": linked_receipt.get("receipt_no") if linked_receipt else (row.get("回执编号") or ""),
                "version_code": adopted_code, "clause": str(clause_text),
                "reason": reason or f"按考核当时实际采用且已生效的 {adopted_code} 安排补训，"
                                    f"新公告/新实施版本不溯及该场历史考核",
                "status": "待补训", "created_at": now_text(),
            })
            task = self.repo.fetch_one("retrain_task", "id=?", (task_id,))
            created = True
            self._append_event({
                "order_no": order["order_no"], "type": "RETRAIN_ARRANGED", "at": now_text(),
                "actor": actor, "reason": f"为培训 id={training_id} 安排补训，依据 {adopted_code} 条款 {clause_text}",
                "ref_type": "retrain_task", "ref_no": task_no,
                "detail": {"training_id": training_id, "version_code": adopted_code,
                           "clause": clause_text},
            })
        with store.edit("skill_training"):
            current = store.find("skill_training", int(training_id))
            current["status"] = "需补训"
            current["pending"] = True
            current["abnormal"] = True
            current["补训依据版本"] = adopted_code
            current["补训条款"] = str(clause_text)
            current["迁移单编号"] = order["order_no"]
            if linked_receipt:
                current["回执编号"] = linked_receipt["receipt_no"]
            current["补训核对结论"] = (verdict or {}).get("verdict", "") or \
                f"补训适用考核当时已生效版本 {adopted_code}"
        return {"ok": True, "created": created, "task": task,
                "entry": store.find("skill_training", int(training_id)), "verdict": verdict,
                "message": f"已用迁移单核对补训依据：该场考核适用 {adopted_code}，待补训记录已登记"}

    # ── 存量标准文献（standard_reg）的日期迁移视图（兼容旧证据）──────
    def legacy_standard_migration(self, as_of: str | None = None) -> dict[str, Any]:
        """把通用「标准管理」模块里的存量标准记录映射成效期窗口。

        旧记录通常只有 ``实施日期`` 与状态/替代版本，没有独立公告日；这里只搬运
        有证据的日期，缺失的公告/废止日期保持 None，绝不臆造——公告与生效
        依旧分开判断。同时反向追踪这些标准被哪些业务记录引用。
        """
        from datetime import date as _date

        today = parse_day(as_of) or _date.today()
        references = self._standard_references()
        items: list[dict[str, Any]] = []
        for row in store.rows("standard_reg"):
            code = str(row.get("标准编号") or "").strip()
            effective = parse_day(row.get("实施日期"))
            legacy_status = str(row.get("status") or "")
            replaces = str(row.get("替代版本") or "").strip()
            if replaces in ("-", "无", ""):
                replaces = ""
            if legacy_status == "已废止":
                phase = "已废止（旧记录状态）"
            elif effective is None:
                phase = "日期待补录"
            elif today < effective:
                phase = "已登记未实施"
            elif legacy_status == "更新中":
                phase = "现行（更新中）"
            else:
                phase = "现行有效"
            items.append({
                "id": row.get("id"),
                "standard_code": code,
                "standard_name": row.get("标准名称"),
                "publisher": row.get("发布机构"),
                "scope": row.get("适用范围"),
                "legacy_status": legacy_status,
                "migrated_effective_date": row.get("实施日期") or None,
                "announce_date": None,
                "repeal_date": None,
                "replaces": replaces or None,
                "phase_as_of": phase,
                "references": references.get(code, []),
                "evidence_note": "原标准文献记录原样保留；公告日/废止日旧证据未记载，"
                                 "迁移时留空待补，不影响已归档回执按关联版本查回。",
            })
        return {
            "ok": True,
            "as_of": today.isoformat(),
            "total": len(items),
            "items": items,
            "rule": "存量日期迁移只搬运有证据的日期；公告日缺失不臆造，公告与生效分开判断。",
        }

    @staticmethod
    def _standard_references() -> dict[str, list[dict[str, Any]]]:
        """扫描各业务模块中以标准编号引用标准的字段（验收标准等旧证据链路）。"""
        targets = [
            ("restore_accept", "验收标准", "验收记录"),
            ("skill_training", "采用标准版本", "培训记录"),
            ("standard_reg", "替代版本", "标准文献"),
        ]
        refs: dict[str, list[dict[str, Any]]] = {}
        for module, field, entity in targets:
            for row in store.rows(module):
                value = str(row.get(field) or "")
                if not value or value in ("-",):
                    continue
                for token in value.replace("，", "、").replace(",", "、").split("、"):
                    code = token.strip()
                    if not code or code in ("修订草案中",):
                        continue
                    refs.setdefault(code, []).append({
                        "module": module, "entity": entity,
                        "record_id": row.get("id"), "field": field,
                        "context": value,
                    })
        return refs

    def list_retrains(self) -> list[dict[str, Any]]:
        tasks = self.repo.fetch_all("retrain_task", order_by="id")
        result = []
        for task in tasks:
            row = store.find("skill_training", task["training_id"]) if task.get("training_id") else None
            item = dict(task)
            item["training"] = self._training_brief(row) if row else None
            result.append(item)
        # 同时纳入 skill_training 中状态为需补训但尚无任务的记录（兼容旧证据）
        linked_ids = {t.get("training_id") for t in tasks}
        for row in store.rows("skill_training"):
            if row.get("status") == "需补训" and row.get("id") not in linked_ids:
                item = {
                    "id": None, "task_no": f"RT-LEGACY-{row['id']}", "training_id": row["id"],
                    "order_no": row.get("迁移单编号", ""), "receipt_no": row.get("回执编号", ""),
                    "version_code": row.get("采用标准版本") or row.get("补训依据版本", ""),
                    "clause": row.get("待补训条款", ""),
                    "reason": row.get("备注说明", ""), "status": "待补训（旧记录兼容）",
                    "created_at": "", "training": self._training_brief(row),
                }
                result.append(item)
        return result

    # ── 场景总览 / 重置 ─────────────────────────────────────────────
    def scenario_overview(self) -> dict[str, Any]:
        detail = self.order_detail(canon.ORDER_NO)
        bundle = self.recover_bundle(canon.ORDER_NO)
        receipts = {r["receipt_no"]: r for r in detail["receipts"]}
        r_old_late = receipts.get("REC-20261112-OLD")
        r_switched = receipts.get("REC-20261104-A")
        r_new = receipts.get("REC-20261120-NEW")
        ingestion_late = self.repo.fetch_one("score_ingestion", "request_no=?",
                                             ("SCORE-20261112-07",))
        checks = [
            {"name": "馆内新条款公告(11-05)早于正式实施(11-15)",
             "pass": (self.get_version(canon.NEW_CODE) or {}).get("museum_notice_date") == "2026-11-05"
                     and (self.get_version(canon.NEW_CODE) or {}).get("effective_date") == "2026-11-15"},
            {"name": "旧班组11-11完成考核、11-12晚一天提交，仍适用2018版且不欠新条款",
             "pass": bool(r_old_late and r_old_late["adopted_version_code"] == canon.OLD_CODE
                          and not (r_old_late.get("judgment") or {}).get("new_clauses_required"))},
            {"name": "12日晚到成绩入库触发回滚",
             "pass": bool(ingestion_late and ingestion_late.get("rollback_triggered")
                          and detail["order"]["read_path"] == "legacy"
                          and any(e["type"] == "ROLLBACK" for e in detail["events"]))},
            {"name": "切换时已收件考核回滚后按原提交找回",
             "pass": bool(r_switched and (r_switched.get("original_submission") or {}).get("request_no")
                          == "SCORE-20261105-02")},
            {"name": "经人确认的废止材料回滚后仍可找回",
             "pass": any(m["material_no"] == "RM-2026-001" and m["confirm_status"] == "已确认"
                         and m.get("confirmer") for m in detail["repeal_materials"])},
            {"name": "完成的培训回执保留当时标准依据与原生效信息",
             "pass": all(r.get("basis_snapshot", {}).get("version_code") and
                         r.get("effectiveness_snapshot") for r in detail["receipts"])},
            {"name": "回执可按关联版本查回（2018版2份、2026版1份）",
             "pass": self.list_receipts(version_code=canon.OLD_CODE)["total"] == 2
                     and self.list_receipts(version_code=canon.NEW_CODE)["total"] == 1},
            {"name": "11-20实施后场次追到确已生效的2026版",
             "pass": bool(r_new and r_new["adopted_version_code"] == canon.NEW_CODE)},
            {"name": "证据找回检查包全部通过", "pass": bundle["all_checks_pass"]},
        ]
        return {
            "ok": True,
            "scenario": "标准效期迁移 canonical 场景（2026-11）",
            "timeline_days": {"公告": "2026-11-05（公告5日）", "晚到成绩": "2026-11-12（12日）",
                               "实施": "2026-11-15（实施15日）", "旧班组考核完成": "2026-11-11",
                               "提交延迟": "1天"},
            "checks": checks,
            "all_checks_pass": all(c["pass"] for c in checks),
            **detail,
            "recovery": bundle,
            "retrains": self.list_retrains(),
        }

    def reset_scenario(self) -> dict[str, Any]:
        self.repo.seed_canonical()
        return self.scenario_overview()

    # ── 内部工具 ────────────────────────────────────────────────────
    def _append_event(self, data: dict[str, Any], conn: Any = None) -> int:
        data.setdefault("event_no", f"EV-{_compact_ts()}-{_short()}")
        data.setdefault("at", now_text())
        data.setdefault("created_at", now_text())
        data.setdefault("detail", {})
        return self.repo.insert("migration_event", data, conn=conn)

    def _receipt_from_verdict(self, *, receipt_no: str, verdict: dict[str, Any],
                              order: dict[str, Any], training_id: int | None,
                              session_title: str, team: str, assessed_on: str,
                              submitted_at: str, received_at: str, score: str, result: str,
                              original_submission: dict[str, Any],
                              read_path_at_issue: str | None) -> dict[str, Any]:
        adopted = verdict.get("adopted_version") or {}
        new_v = verdict.get("new_version") or {}
        return {
            "receipt_no": receipt_no,
            "training_id": training_id,
            "session_title": session_title,
            "team": team,
            "assessed_on": assessed_on,
            "submitted_at": submitted_at,
            "received_at": received_at,
            "issued_at": now_text(),
            "score": score,
            "result": result,
            "order_no": order.get("order_no"),
            "adopted_version_code": verdict.get("adopted_version_code") or adopted.get("version_code"),
            "read_path_at_issue": read_path_at_issue or order.get("read_path"),
            "basis_snapshot": adopted,
            "effectiveness_snapshot": {
                "assessed_on": assessed_on,
                "new_version_code": new_v.get("version_code"),
                "new_museum_notice_date": new_v.get("museum_notice_date"),
                "new_effective_date": new_v.get("effective_date"),
                "new_announced": verdict.get("announced_but_not_effective") or (
                    bool(new_v) and parse_day(new_v.get("museum_notice_date") or new_v.get("publish_date"))
                    and parse_day(assessed_on) and
                    parse_day(assessed_on) >= parse_day(new_v.get("museum_notice_date") or new_v.get("publish_date"))),
                "announced_but_not_effective": verdict.get("announced_but_not_effective"),
                "new_clauses_required": verdict.get("new_clauses_required"),
            },
            "applicable_clauses": verdict.get("applicable_clauses") or [],
            "judgment": {
                "verdict": verdict.get("verdict"),
                "segment": verdict.get("segment"),
                "new_clauses_required": verdict.get("new_clauses_required"),
                "announced_but_not_effective": verdict.get("announced_but_not_effective"),
                "must_not_mark_deficient_on_new_clauses":
                    verdict.get("must_not_mark_deficient_on_new_clauses"),
                "rule_trace": verdict.get("rule_trace"),
            },
            "original_submission": original_submission,
            "status": "有效",
            "created_at": now_text(),
        }

    def _link_training(self, training_id: int, receipt: dict[str, Any],
                       verdict: dict[str, Any], order: dict[str, Any]) -> None:
        self._persist_training_verdict(
            training_id, receipt, verdict, order, complete_status=False)

    def _persist_training_verdict(
        self, training_id: int, receipt: dict[str, Any], verdict: dict[str, Any],
        order: dict[str, Any], *, score: str | None = None, result: str | None = None,
        complete_status: bool,
    ) -> dict[str, Any] | None:
        """在主库存事务内把迁移核对结论与回执编号写回技艺培训记录。"""
        with store.edit("skill_training"):
            current = store.find("skill_training", int(training_id))
            if current is None:
                return None
            self._apply_training_verdict(
                current, receipt, verdict, order,
                score=score, result=result, complete_status=complete_status)
        return store.find("skill_training", int(training_id))

    def _apply_training_verdict(self, row: dict[str, Any], receipt: dict[str, Any],
                                verdict: dict[str, Any], order: dict[str, Any], *,
                                score: str | None = None, result: str | None = None,
                                complete_status: bool) -> None:
        row["迁移单编号"] = order.get("order_no")
        row["回执编号"] = receipt.get("receipt_no")
        row["采用标准版本"] = receipt.get("adopted_version_code")
        basis = receipt.get("basis_snapshot") or {}
        row["标准依据"] = f"{basis.get('version_code')} {basis.get('name', '')}".strip()
        row["标准公告日期"] = basis.get("museum_notice_date") or basis.get("publish_date") or ""
        row["标准实施日期"] = basis.get("effective_date") or ""
        row["标准废止日期"] = basis.get("repeal_date") or ""
        clauses = receipt.get("applicable_clauses") or verdict.get("applicable_clauses") or []
        row["考核适用条款"] = "、".join(c.get("clause_id", str(c)) if isinstance(c, dict) else str(c)
                                       for c in clauses)
        row["迁移核对结论"] = verdict.get("verdict", "")
        row["公告生效分开判断"] = "公告≠生效，按考核完成日适用已生效版本"
        if score is not None:
            row["考核结果"] = score
        if result:
            row["考核结果"] = result
        if complete_status:
            row["status"] = "考核通过"
            row["pending"] = False
            # 迁移核对不产生负向异常；旧班组不因新条款公告被标记 abnormal
            row["abnormal"] = False


migration_service = MigrationService()
