"""锅班接手签 / 实物转手 / 恢复办结领域测试。

覆盖故事主线：
- 代理权限归属实际锅位与班次，不共享给另一锅位；
- 萎凋只给凭签工位送料，受理返回受理号但投料记录尚未写入；
- 同一锅位两人处理同一袋茶，当面签清后才允许转手；
- 原草稿直接记录杀青被拦截，必须凭受理号恢复那笔已受理请求；
- 真实交料最多成功一次，未代办/违规转交不能成为已投；
- 萎凋送料清单只投料、只扣减一次，保留验收身份与接手号。
"""
from __future__ import annotations

import unittest

from app.store import store
from app.services import service_for
from app.services.wok_handover import (
    ST_ACCEPTED,
    ST_COMPLETED,
    ST_TRANSFERRED,
    wok_handover_service as wok,
)

JIA = "甲班锅工A"     # WOK-01 甲班
YI = "乙班锅工B"      # WOK-01 乙班
BING = "甲班锅工C"    # WOK-02 甲班（另一锅位）


class WokHandoverTestCase(unittest.TestCase):

    def setUp(self) -> None:
        # 每个用例使用独立的新锅位/资格/萎凋袋，避免与其它测试共享状态
        self.station_id = store.next_id("wok_station")
        self.station_no = f"WOK-T{self.station_id}"
        store.rows("wok_station").append({
            "id": self.station_id, "锅位编号": self.station_no,
            "锅位名称": f"测试锅{self.station_id}", "状态": "启用",
        })
        for seq, (person, shift) in enumerate([(JIA, "甲班"), (YI, "乙班"), (BING, "甲班")], start=1):
            qid = store.next_id("wok_qualification")
            # BING 只挂在另一个固定锅位 WOK-02，模拟跨锅位资格
            q_station = "WOK-02" if person == BING else self.station_no
            store.rows("wok_qualification").append({
                "id": qid, "锅位编号": q_station, "班次": shift,
                "人员": person, "资格状态": "有效",
            })

        wid = store.next_id("withering")
        self.withering = {
            "id": wid, "status": "已确认", "pending": False, "abnormal": False,
            "登记编号": f"WITH-T{wid}", "批次号": f"BATCH-WOK-{wid}",
            "负责人": "萎凋测试员", "鲜叶重量": "100", "失水率": "30",
            "产出重量": 70.0,
        }
        store.rows("withering").append(self.withering)
        self.withering_id = wid

    def _issue_and_accept(self) -> tuple[str, dict]:
        ticket, msg = wok.issue_ticket({
            "锅位编号": self.station_no, "班次": "甲班", "持签人员": JIA,
            "萎凋记录ID": self.withering_id,
        })
        self.assertIsNotNone(ticket, msg)
        intake, msg = wok.accept_material(
            {"接手签号": ticket["接手签号"], "验收人员": JIA},
            request_id=f"accept-{self.station_no}",
        )
        self.assertIsNotNone(intake, msg)
        return ticket["接手签号"], intake

    def test_qualification_is_bound_to_station_and_shift(self):
        """代理权限归属实际锅位与班次，另一锅位资格不能在本锅位签发。"""
        ticket, msg = wok.issue_ticket({
            "锅位编号": self.station_no, "班次": "甲班",
            "持签人员": BING, "萎凋记录ID": self.withering_id,
        })
        self.assertIsNone(ticket)
        self.assertIn("资格", msg)

        missing, msg = wok.issue_ticket({
            "锅位编号": "WOK-NOT-EXIST", "班次": "甲班",
            "持签人员": JIA, "萎凋记录ID": self.withering_id,
        })
        self.assertIsNone(missing)

    def test_accept_returns_intake_no_but_feed_not_written(self):
        """受理后拿到受理号，杀青草稿已建但投料记录/扣减尚未写入。"""
        _, intake = self._issue_and_accept()
        self.assertEqual(intake["状态"], ST_ACCEPTED)
        self.assertTrue(intake["受理号"].startswith("JSS-"))
        draft = store.find("fixing", intake["杀青草稿ID"])
        self.assertIsNotNone(draft)
        self.assertEqual(draft["status"], "草稿")
        self.assertEqual(draft["来源"], "锅班接手")
        # 没有任何投料台账，萎凋未扣减
        self.assertFalse(any(
            r["萎凋记录ID"] == self.withering_id for r in store.rows("wok_feed_ledger")))
        self.assertNotEqual(self.withering.get("投料状态"), "已投料")

        # 已接受实物可查当时验收身份和接手号
        detail = wok.get_request_status(intake["受理号"])
        self.assertEqual(detail["验收人员"], JIA)
        self.assertEqual(detail["接手号"], intake["id"])
        self.assertEqual(detail["结论"], "继续办结")

    def test_accept_request_is_idempotent_and_ticket_single_use(self):
        """受理请求幂等；同一接手签只能成功接手一次。"""
        ticket, msg = wok.issue_ticket({
            "锅位编号": self.station_no, "班次": "甲班", "持签人员": JIA,
            "萎凋记录ID": self.withering_id,
        })
        self.assertIsNotNone(ticket, msg)
        req = f"idem-accept-{self.station_no}"
        first, msg1 = wok.accept_material(
            {"接手签号": ticket["接手签号"], "验收人员": JIA}, request_id=req)
        self.assertIsNotNone(first)
        second, msg2 = wok.accept_material(
            {"接手签号": ticket["接手签号"], "验收人员": JIA}, request_id=req)
        self.assertIsNotNone(second)
        self.assertEqual(second["id"], first["id"])
        self.assertIn("幂等", msg2)

        # 换请求号再交同一张签仍被拒
        third, msg3 = wok.accept_material(
            {"接手签号": ticket["接手签号"], "验收人员": JIA}, request_id="other")
        self.assertIsNone(third)
        self.assertIn("不能重复接手", msg3)

    def test_direct_draft_fixing_and_illegal_transfer_cannot_become_fed(self):
        """原草稿直接记录杀青、未签清代办结、跨锅位转交均不能成为已投。"""
        _, intake = self._issue_and_accept()
        draft = store.find("fixing", intake["杀青草稿ID"])
        fixing_svc = service_for("fixing")

        # 乙从原草稿尝试记录杀青 → 拦截
        blocked, msg = fixing_svc.run_action(draft["id"], "记录杀青")
        self.assertIsNone(blocked)
        self.assertIn("受理号", msg)

        # 乙未签清即恢复办结 → 拒绝
        blocked, msg = wok.resume_intake(intake["受理号"], YI)
        self.assertIsNone(blocked)
        self.assertIn("持签人", msg)

        # 跨锅位人员接交 → 拒绝
        blocked, msg = wok.transfer_material(intake["id"], {
            "移交人": JIA, "接交人": BING,
            "移交人签认": "甲", "接交人签认": "丙",
        })
        self.assertIsNone(blocked)
        self.assertIn("锅位", msg)

        # 缺签认 → 拒绝
        blocked, msg = wok.transfer_material(intake["id"], {
            "移交人": JIA, "接交人": YI,
            "移交人签认": "", "接交人签认": "乙",
        })
        self.assertIsNone(blocked)
        self.assertIn("签认", msg)

    def test_signed_transfer_then_resume_completes_once(self):
        """双方签清转手后，乙凭原受理号恢复办结，只投料扣减一次。"""
        _, intake = self._issue_and_accept()
        intake_id = intake["id"]
        intake_no = intake["受理号"]
        draft_id = intake["杀青草稿ID"]

        # 当面交接签清
        ledger, msg = wok.transfer_material(intake_id, {
            "移交人": JIA, "接交人": YI,
            "移交人签认": "甲签认", "接交人签认": "乙签认",
        })
        self.assertIsNotNone(ledger, msg)
        self.assertEqual(ledger["移交人"], JIA)
        self.assertEqual(ledger["接交人"], YI)

        moved = wok.get_intake(intake_id)
        self.assertEqual(moved["状态"], ST_TRANSFERRED)
        self.assertEqual(moved["当前持签人"], YI)
        # 已发生的实物接手与原经手人保留
        self.assertEqual(moved["验收人员"], JIA)
        self.assertEqual(wok.get_request_status(intake_no)["结论"], "已有接续人")

        # 交班后甲不能再办结
        blocked, _ = wok.resume_intake(intake_no, JIA)
        self.assertIsNone(blocked)
        # 乙仍不能直接从草稿记杀青
        blocked, _ = service_for("fixing").run_action(draft_id, "记录杀青")
        self.assertIsNone(blocked)

        # 乙恢复甲那笔尚未写入的已受理请求
        done, msg = wok.resume_intake(
            intake_no, YI, request_id=f"resume-{intake_no}",
            values={"锅温设定": "260", "杀青时长": "12", "投叶量": "70", "失重率": "10"},
        )
        self.assertIsNotNone(done, msg)
        self.assertEqual(done["状态"], ST_COMPLETED)
        self.assertEqual(done["验收人员"], JIA)
        self.assertEqual(done["办结人员"], YI)

        fix_row = store.find("fixing", done["投料记录ID"])
        self.assertEqual(fix_row["status"], "已确认")
        self.assertEqual(fix_row["负责人"], YI)
        self.assertEqual(fix_row["产出重量"], 63.0)

        # 真实交料最多成功一次
        again, msg = wok.resume_intake(intake_no, YI, request_id="dup")
        self.assertIsNone(again)
        self.assertIn("重复投料", msg)
        # 同请求号幂等
        idem, msg = wok.resume_intake(
            intake_no, YI, request_id=f"resume-{intake_no}")
        self.assertIsNotNone(idem)
        self.assertIn("幂等", msg)
        # 办结后禁止再转手
        blocked, _ = wok.transfer_material(intake_id, {
            "移交人": YI, "接交人": JIA,
            "移交人签认": "乙", "接交人签认": "甲",
        })
        self.assertIsNone(blocked)

    def test_feed_list_records_single_deduction_with_identity(self):
        """萎凋送料清单：只投料、扣减一次，并保留验收身份/接手号/经手人。"""
        _, intake = self._issue_and_accept()
        _, msg = wok.transfer_material(intake["id"], {
            "移交人": JIA, "接交人": YI,
            "移交人签认": "甲签认", "接交人签认": "乙签认",
        })
        self.assertIsNotNone(_, msg)
        done, msg = wok.complete_intake(
            intake["id"], YI,
            values={"锅温设定": "240", "杀青时长": "10", "投叶量": "70", "失重率": "10"},
        )
        self.assertIsNotNone(done, msg)

        rows = [r for r in wok.get_feed_list() if r["萎凋记录ID"] == self.withering_id]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["投料状态"], "已投料")
        self.assertEqual(row["投料受理号"], intake["受理号"])
        self.assertEqual(row["投料人员"], YI)
        self.assertEqual(row["投料扣减"], "70")
        ledger_rows = [r for r in store.rows("wok_feed_ledger")
                       if r["萎凋记录ID"] == self.withering_id]
        self.assertEqual(len(ledger_rows), 1)

        # 已投料的袋不能再签发送料
        ticket, msg = wok.issue_ticket({
            "锅位编号": self.station_no, "班次": "乙班", "持签人员": YI,
            "萎凋记录ID": self.withering_id,
        })
        self.assertIsNone(ticket)
        self.assertIn("已投料", msg)

    def test_withdrawn_draft_and_unconfirmed_withering_block_resume(self):
        """草稿被撤回或萎凋记录变为非已确认时，受理请求不能办结。"""
        _, intake = self._issue_and_accept()
        draft = store.find("fixing", intake["杀青草稿ID"])
        # 杀青草稿被撤回
        draft["status"] = "已撤回"
        blocked, msg = wok.complete_intake(intake["id"], JIA)
        self.assertIsNone(blocked)
        self.assertIn("已撤回", msg)

        # 恢复草稿后再把萎凋改为待确认
        draft["status"] = "草稿"
        self.withering["status"] = "待确认"
        blocked, msg = wok.complete_intake(intake["id"], JIA)
        self.assertIsNone(blocked)
        self.assertIn("未确认", msg)


if __name__ == "__main__":
    unittest.main()
