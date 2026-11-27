"""锅班接手领域服务。

解决杀青环节此前只有负责人、缺少按锅位交料验收代理权限的问题：

1. 锅班接手签：萎凋只给凭签、可实际记录杀青的工位送料；签的代理权限归属
   实际锅位与班次，不得共享给另一个锅位。
2. 实物接手（受理）：有资格人员凭签接过实物，工作台返回受理号，并在杀青表
   生成草稿；此时实际投料记录尚未写入。
3. 签清移交：只有现场双方签认才允许办理实物转手；转手登记独立保留双方经手人，
   代理权限不跨锅位。
4. 恢复办结：从原草稿直接记录杀青不被承认，必须凭受理号恢复那笔已受理请求；
   真实交料最多成功一次，未代办或违规转交不能成为已投。
5. 萎凋送料清单：每袋萎凋茶只投料、只扣减一次，并保留当时验收身份与接手号。
"""
from __future__ import annotations

import time
from typing import Any

from app.store import store
from app.services.fixing import FixingService

# 内部表名
T_STATION = "wok_station"
T_QUAL = "wok_qualification"
T_TICKET = "wok_handover_ticket"
T_INTAKE = "wok_material_intake"
T_TRANSFER = "wok_transfer_ledger"
T_FEED = "wok_feed_ledger"

# 受理单状态
ST_ACCEPTED = "待办结"      # 已受理、实际投料记录尚未写入
ST_TRANSFERRED = "已转手"   # 实物已当面签清移交给接续人
ST_COMPLETED = "已办结"     # 已实际记录杀青并投料扣减

# 接手签状态
TK_ISSUED = "待接手"
TK_HELD = "已接手"
TK_FLOWED = "已流转"
TK_DONE = "已办结"


class WokHandoverService:
    """锅位/班次维度的交料验收代理与一次性投料领域服务。"""

    def __init__(self) -> None:
        self.fixing_svc = FixingService()

    # ── 编号生成 ──

    @staticmethod
    def _seq(prefix: str, table: str) -> str:
        next_id = store.next_id(table)
        return f"{prefix}-{next_id:04d}"

    # ── 锅位与资格 ──

    def list_stations(self) -> list[dict[str, Any]]:
        return [dict(r) for r in store.rows(T_STATION)]

    def list_qualifications(self, station_no: str | None = None,
                            shift: str | None = None) -> list[dict[str, Any]]:
        rows = store.rows(T_QUAL)
        result = rows
        if station_no:
            result = [r for r in result if r.get("锅位编号") == station_no]
        if shift:
            result = [r for r in result if r.get("班次") == shift]
        return [dict(r) for r in result]

    def _find_station(self, station_no: str) -> dict[str, Any] | None:
        return next((r for r in store.rows(T_STATION)
                     if r.get("锅位编号") == station_no), None)

    def has_qualification(self, person: str, station_no: str,
                          shift: str | None = None) -> bool:
        """资格归属实际锅位（可再限定班次）；另一锅位的资格不算数。"""
        for row in store.rows(T_QUAL):
            if row.get("资格状态") != "有效":
                continue
            if row.get("人员") != person or row.get("锅位编号") != station_no:
                continue
            if shift is not None and row.get("班次") != shift:
                continue
            return True
        return False

    # ── 锅班接手签 ──

    def issue_ticket(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        station_no = str(values.get("锅位编号", "")).strip()
        shift = str(values.get("班次", "")).strip()
        person = str(values.get("持签人员", "")).strip()
        withering_id = values.get("萎凋记录ID")

        if not station_no or not shift or not person:
            return None, "锅位编号、班次、持签人员均为签发票据的必填项"
        station = self._find_station(station_no)
        if station is None:
            return None, f"锅位 {station_no} 不存在"
        if station.get("状态") != "启用":
            return None, f"锅位 {station_no} 已停用，不能签发接手签"
        # 代理权限归属实际锅位与班次：持签人必须具备本锅位本班次资格
        if not self.has_qualification(person, station_no, shift):
            return None, f"{person} 不具备锅位 {station_no} {shift} 的验收代理资格，不能签发锅班接手签"

        withering = None
        if withering_id is not None:
            withering = store.find("withering", int(withering_id))
            if withering is None:
                return None, f"萎凋记录 {withering_id} 不存在"
            if withering.get("status") != "已确认":
                return None, f"萎凋记录 {withering_id} 未确认，不能向杀青锅位送料"
            if store.is_frozen("withering", int(withering_id)):
                return None, f"萎凋记录 {withering_id} 已被冻结，不能签发送料"
            if withering.get("投料状态") == "已投料":
                return None, f"萎凋记录 {withering_id} 已投料扣减，不能重复签发送料"

        ticket = {
            "id": store.next_id(T_TICKET),
            "接手签号": self._seq("QSS", T_TICKET),
            "锅位编号": station_no,
            "班次": shift,
            "持签人员": person,
            "现持签人": person,
            "萎凋记录ID": int(withering_id) if withering_id is not None else None,
            "批次号": withering.get("批次号") if withering else values.get("批次号", ""),
            "状态": TK_ISSUED,
            "签发时间": time.time(),
            "备注": values.get("备注", ""),
        }
        store.rows(T_TICKET).append(ticket)
        store.log_event(T_TICKET, ticket["id"], "issue_ticket",
                        {"station": station_no, "shift": shift, "person": person})
        return dict(ticket), "锅班接手签已签发"

    def list_tickets(self) -> list[dict[str, Any]]:
        return [dict(r) for r in store.rows(T_TICKET)]

    # ── 萎凋送料清单 ──

    def get_feed_list(self) -> list[dict[str, Any]]:
        """萎凋送料清单：标注每袋萎凋茶的投料/扣减状态，保证只投料、扣减一次。"""
        feed_by_withering = {row["萎凋记录ID"]: row for row in store.rows(T_FEED)}
        result = []
        for row in store.rows("withering"):
            feed = feed_by_withering.get(row["id"])
            result.append({
                "萎凋记录ID": row["id"],
                "登记编号": row.get("登记编号", ""),
                "批次号": row.get("批次号", ""),
                "负责人": row.get("负责人", ""),
                "status": row.get("status", ""),
                "投料状态": row.get("投料状态", "未投料"),
                "投料受理号": row.get("投料受理号", ""),
                "投料扣减": row.get("投料扣减", 0),
                "投料人员": feed.get("投料人员", "") if feed else "",
                "投料号": feed.get("投料号", "") if feed else "",
            })
        return result

    # ── 实物接手（受理，返回受理号 + 杀青草稿）──

    def accept_material(self, values: dict[str, Any],
                        request_id: str = "") -> tuple[dict[str, Any] | None, str]:
        ticket_no = str(values.get("接手签号", "")).strip()
        person = str(values.get("验收人员", "")).strip()
        withering_id = values.get("萎凋记录ID")

        if not ticket_no or not person:
            return None, "接手签号与验收人员为实物接手必填项"

        # 请求幂等：同一受理请求重复提交直接返回原受理结果
        if request_id:
            cached = store.check_idempotent(request_id)
            if cached:
                return cached.get("entry"), f"幂等: {cached.get('message', '已受理')}"

        ticket = next((r for r in store.rows(T_TICKET)
                       if r.get("接手签号") == ticket_no), None)
        if ticket is None:
            return None, f"接手签 {ticket_no} 不存在"
        if ticket.get("状态") != TK_ISSUED:
            return None, f"接手签 {ticket_no} 当前状态为「{ticket.get('状态')}」，不能重复接手实物"
        if ticket.get("现持签人") != person:
            return None, f"{person} 不是接手签 {ticket_no} 的持签人，无权凭签接手"
        # 资格必须归属签上的实际锅位与班次
        if not self.has_qualification(person, ticket["锅位编号"], ticket["班次"]):
            return None, f"{person} 不具备锅位 {ticket['锅位编号']} {ticket['班次']} 资格，不能接手实物"

        target_withering_id = int(withering_id) if withering_id is not None else ticket.get("萎凋记录ID")
        if target_withering_id is None:
            return None, "接手签未绑定萎凋记录，且本次未指定萎凋记录ID"
        withering = store.find("withering", target_withering_id)
        if withering is None:
            return None, f"萎凋记录 {target_withering_id} 不存在"
        if withering.get("status") != "已确认":
            return None, f"萎凋记录 {target_withering_id} 未确认，不能交接给杀青工位"
        if store.is_frozen("withering", target_withering_id):
            return None, f"萎凋记录 {target_withering_id} 已被冻结，不能交接实物"
        # 同一袋茶最多成功交料一次
        if any(r.get("萎凋记录ID") == target_withering_id for r in store.rows(T_FEED)):
            return None, f"萎凋记录 {target_withering_id} 已实际投料，不能重复接手"
        if withering.get("投料状态") == "已投料":
            return None, f"萎凋记录 {target_withering_id} 已投料扣减，不能重复交接"

        # 在杀青表生成草稿（实际投料记录此时尚未写入）
        draft_values = {
            "锅温设定": values.get("锅温设定", "220"),
            "杀青时长": values.get("杀青时长", "10"),
            "投叶量": values.get("投叶量", withering.get("产出重量") or "10"),
            "失重率": values.get("失重率", "8"),
            "登记编号": f"{withering.get('批次号', 'BATCH')}-FIX-DRAFT",
            "批次号": withering.get("批次号", ""),
            "上游工序": "withering",
            "上游记录ID": target_withering_id,
            "负责人": person,
        }
        draft, errors = self.fixing_svc.create_entry(draft_values)
        if draft is None:
            return None, f"杀青草稿创建失败：{'、'.join(errors)}"
        # 锅班接手链路标记（这些字段不在通用字段表，直接写在草稿行上）
        draft["来源"] = "锅班接手"
        draft["锅位编号"] = ticket["锅位编号"]
        draft["班次"] = ticket["班次"]
        draft["验收人员"] = person
        draft["萎凋记录ID"] = target_withering_id

        intake_id = store.next_id(T_INTAKE)
        intake_no = self._seq("JSS", T_INTAKE)
        draft["受理号"] = intake_no
        intake = {
            "id": intake_id,
            "接手号": intake_id,
            "受理号": intake_no,
            "接手签号": ticket_no,
            "萎凋记录ID": target_withering_id,
            "批次号": withering.get("批次号", ""),
            "锅位编号": ticket["锅位编号"],
            "班次": ticket["班次"],
            "验收人员": person,              # 当时验收身份，转手后仍保留
            "当前持签人": person,
            "状态": ST_ACCEPTED,
            "杀青草稿ID": draft["id"],
            "投料记录ID": None,
            "受理请求号": request_id,
            "受理时间": time.time(),
            "办结人员": "",
            "办结时间": None,
        }
        store.rows(T_INTAKE).append(intake)

        ticket["状态"] = TK_HELD
        ticket["现持签人"] = person
        store.log_event(T_INTAKE, intake_id, "accept_material",
                        {"ticket": ticket_no, "person": person,
                         "withering_id": target_withering_id, "draft_id": draft["id"]})

        result = {"entry": dict(intake), "message": f"实物已受理，受理号 {intake_no}，杀青草稿 {draft['id']} 待办结"}
        if request_id:
            store.record_idempotent(request_id, result)
        return dict(intake), result["message"]

    def list_intakes(self) -> list[dict[str, Any]]:
        return [dict(r) for r in store.rows(T_INTAKE)]

    def get_intake(self, intake_id: int) -> dict[str, Any] | None:
        row = store.find(T_INTAKE, intake_id)
        return dict(row) if row else None

    def find_intake_by_no(self, request_no: str) -> dict[str, Any] | None:
        return next((r for r in store.rows(T_INTAKE)
                     if r.get("受理号") == request_no), None)

    # ── 当面签清转手 ──

    def transfer_material(self, intake_id: int,
                          values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        from_person = str(values.get("移交人", "")).strip()
        to_person = str(values.get("接交人", "")).strip()
        from_sign = str(values.get("移交人签认", "")).strip()
        to_sign = str(values.get("接交人签认", "")).strip()

        intake = store.find(T_INTAKE, intake_id)
        if intake is None:
            return None, f"受理记录 {intake_id} 不存在"
        if intake["状态"] == ST_COMPLETED:
            return None, "该袋茶已实际投料办结，不能再办理实物转手"
        if not from_person or not to_person:
            return None, "移交人与接交人必须同时填写"
        if from_person == to_person:
            return None, "移交人与接交人不能为同一人"
        # 只有现场双方签认才允许办理实物转手
        if not from_sign or not to_sign:
            return None, "实物转手必须由移交双方现场签认，缺少任一签认均不能登记"

        if intake["当前持签人"] != from_person:
            return None, f"{from_person} 不是该袋茶当前持签人，无权移交"
        station_no = intake["锅位编号"]
        # 代理权限归属实际锅位：双方都必须是本锅位有资格人员，资格不得共享给另一锅位
        if not self.has_qualification(from_person, station_no):
            return None, f"移交人 {from_person} 不具备锅位 {station_no} 资格"
        if not self.has_qualification(to_person, station_no):
            return None, f"接交人 {to_person} 不具备锅位 {station_no} 资格，违规转交不予登记"

        ticket = next((r for r in store.rows(T_TICKET)
                       if r.get("接手签号") == intake["接手签号"]), None)
        if ticket is not None and ticket.get("现持签人") != from_person:
            return None, "接手签持签人与移交人不一致，不能转手"

        ledger = {
            "id": store.next_id(T_TRANSFER),
            "转手号": self._seq("ZS", T_TRANSFER),
            "受理号": intake["受理号"],
            "接手号": intake["id"],
            "萎凋记录ID": intake["萎凋记录ID"],
            "批次号": intake["批次号"],
            "锅位编号": station_no,
            "移交人": from_person,
            "接交人": to_person,
            "移交人签认": from_sign,
            "接交人签认": to_sign,
            "转手时间": time.time(),
            "备注": values.get("备注", ""),
        }
        store.rows(T_TRANSFER).append(ledger)

        # 接续人接管签与实物；原验收身份（验收人员）与原经手记录保留不动
        intake["当前持签人"] = to_person
        intake["状态"] = ST_TRANSFERRED
        if ticket is not None:
            ticket["现持签人"] = to_person
            ticket["状态"] = TK_FLOWED
        store.log_event(T_TRANSFER, ledger["id"], "transfer_material",
                        {"intake": intake_id, "from": from_person, "to": to_person})
        return dict(ledger), f"实物转手已签清登记，接续人 {to_person} 可凭原受理号 {intake['受理号']} 恢复办结"

    def list_transfers(self) -> list[dict[str, Any]]:
        return [dict(r) for r in store.rows(T_TRANSFER)]

    # ── 恢复受理请求并实际记录杀青（唯一投料入口）──

    def resume_intake(self, request_no: str, operator: str,
                      request_id: str = "",
                      values: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        intake = self.find_intake_by_no(request_no)
        if intake is None:
            return None, f"受理号 {request_no} 不存在，未代办的签不能成为已投"
        return self._complete_intake(intake, operator, request_id, values or {})

    def complete_intake(self, intake_id: int, operator: str,
                        request_id: str = "",
                        values: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        intake = store.find(T_INTAKE, intake_id)
        if intake is None:
            return None, f"受理记录 {intake_id} 不存在"
        return self._complete_intake(intake, operator, request_id, values or {})

    def _complete_intake(self, intake: dict[str, Any], operator: str,
                         request_id: str, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        operator = (operator or "").strip()
        if not operator:
            return None, "办结必须登记实际经手人"

        # 已办结：真实交料最多成功一次
        if intake["状态"] == ST_COMPLETED:
            if request_id and intake.get("办结请求号") == request_id:
                return dict(intake), f"幂等: 受理号 {intake['受理号']} 已办结"
            return None, f"受理号 {intake['受理号']} 已实际投料，不能重复投料"

        # 只有当前持签人可以办结：违规转交（未签清）的人办不了
        if intake["当前持签人"] != operator:
            return None, f"{operator} 不是受理号 {intake['受理号']} 的当前持签人，未签清转手不能代为记录杀青"
        if not self.has_qualification(operator, intake["锅位编号"]):
            return None, f"{operator} 不具备锅位 {intake['锅位编号']} 资格，不能记录杀青"

        draft = store.find("fixing", int(intake["杀青草稿ID"]))
        if draft is None:
            return None, f"杀青草稿 {intake['杀青草稿ID']} 不存在，无法恢复受理请求"
        if draft.get("status") == "已撤回":
            return None, f"杀青草稿 {draft['id']} 已撤回，受理请求不能继续办结"
        if store.is_frozen("fixing", draft["id"]):
            return None, f"杀青草稿 {draft['id']} 已被冻结，不能办结"
        withering = store.find("withering", int(intake["萎凋记录ID"]))
        if withering is None:
            return None, f"萎凋记录 {intake['萎凋记录ID']} 不存在"
        if withering.get("status") != "已确认":
            return None, (f"萎凋记录 {withering['id']} 当前状态为「{withering.get('status')}」，"
                          "未确认的送料不能记录杀青")
        if store.is_frozen("withering", withering["id"]):
            return None, f"萎凋记录 {withering['id']} 已被冻结，不能投料"
        # 台账兜底：同一袋萎凋茶只投料一次
        if any(r.get("萎凋记录ID") == withering["id"] for r in store.rows(T_FEED)):
            return None, f"萎凋记录 {withering['id']} 已投料扣减，真实交料最多成功一次"

        # 恢复草稿并写入实际杀青记录（最后记杀青保留实际办结经手人）
        for field in ("锅温设定", "杀青时长", "投叶量", "失重率"):
            if values.get(field) not in (None, ""):
                draft[field] = values[field]
        validation_errors = self.fixing_svc.validate_entry(draft)
        if validation_errors:
            return None, f"杀青记录校验失败：{'、'.join(validation_errors)}"

        upstream_weight = withering.get("产出重量")
        if upstream_weight is None:
            upstream_weight = withering.get("鲜叶重量", 0)
        draft["上游重量"] = upstream_weight
        ok, reason = self.fixing_svc.on_confirm(draft, "记录杀青")
        if not ok:
            return None, reason or "杀青确认被业务规则拒绝"
        draft["status"] = "已确认"
        draft["pending"] = False
        draft["abnormal"] = False
        draft["负责人"] = operator
        draft["办结受理号"] = intake["受理号"]
        store.log_event("fixing", draft["id"], "记录杀青",
                        {"受理号": intake["受理号"], "operator": operator, "source": "锅班接手"})

        # 萎凋送料台账：只投料、只扣减一次
        feed = {
            "id": store.next_id(T_FEED),
            "投料号": self._seq("TL", T_FEED),
            "萎凋记录ID": withering["id"],
            "批次号": intake["批次号"],
            "受理号": intake["受理号"],
            "接手号": intake["id"],
            "杀青记录ID": draft["id"],
            "锅位编号": intake["锅位编号"],
            "投料人员": operator,
            "扣减重量": draft.get("投叶量"),
            "扣减状态": "已扣减",
            "投料时间": time.time(),
        }
        store.rows(T_FEED).append(feed)
        withering["投料状态"] = "已投料"
        withering["投料受理号"] = intake["受理号"]
        withering["投料扣减"] = draft.get("投叶量")
        withering["投料号"] = feed["投料号"]

        intake["状态"] = ST_COMPLETED
        intake["投料记录ID"] = draft["id"]
        intake["办结人员"] = operator
        intake["办结时间"] = time.time()
        intake["办结请求号"] = request_id
        ticket = next((r for r in store.rows(T_TICKET)
                       if r.get("接手签号") == intake["接手签号"]), None)
        if ticket is not None:
            ticket["状态"] = TK_DONE
        store.log_event(T_INTAKE, intake["id"], "complete_intake",
                        {"operator": operator, "fixing_id": draft["id"], "feed_id": feed["id"]})

        return dict(intake), f"受理号 {intake['受理号']} 已恢复办结，杀青记录 {draft['id']} 写入，萎凋料扣减一次"

    # ── 受理号回查：继续办结还是已有接续人 ──

    def get_request_status(self, request_no: str) -> dict[str, Any] | None:
        intake = self.find_intake_by_no(request_no)
        if intake is None:
            return None
        if intake["状态"] == ST_COMPLETED:
            conclusion = "已办结"
        elif intake["状态"] == ST_TRANSFERRED:
            conclusion = "已有接续人"
        else:
            conclusion = "继续办结"
        transfers = [dict(r) for r in store.rows(T_TRANSFER)
                     if r.get("受理号") == request_no]
        feed = next((dict(r) for r in store.rows(T_FEED)
                     if r.get("受理号") == request_no), None)
        return {
            "受理号": intake["受理号"],
            "接手号": intake["id"],
            "状态": intake["状态"],
            "结论": conclusion,
            "验收人员": intake["验收人员"],
            "当前持签人": intake["当前持签人"],
            "锅位编号": intake["锅位编号"],
            "班次": intake["班次"],
            "萎凋记录ID": intake["萎凋记录ID"],
            "杀青草稿ID": intake["杀青草稿ID"],
            "投料记录ID": intake["投料记录ID"],
            "转手记录": transfers,
            "投料台账": feed,
        }


wok_handover_service = WokHandoverService()
