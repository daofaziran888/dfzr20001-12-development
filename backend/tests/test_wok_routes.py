"""锅班接手 HTTP 路由测试：不依赖 httpx，直接通过 ASGI 协议调用应用。"""
from __future__ import annotations

import asyncio
import json
import unittest

from app.main import app
from app.store import store


async def asgi_call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    raw = json.dumps(body).encode() if body is not None else b""
    messages: list[dict] = []
    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")] if raw else [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }

    async def receive() -> dict:
        if raw:
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict) -> None:
        messages.append(message)

    await app(scope, receive, send)
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    chunks = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return status, json.loads(chunks or b"{}")


class WokRoutesTestCase(unittest.TestCase):

    def setUp(self) -> None:
        sid = store.next_id("wok_station")
        self.station_no = f"WOK-H{sid}"
        store.rows("wok_station").append({
            "id": sid, "锅位编号": self.station_no,
            "锅位名称": "HTTP测试锅", "状态": "启用",
        })
        for person, shift in (("甲班锅工A", "甲班"), ("乙班锅工B", "乙班")):
            store.rows("wok_qualification").append({
                "id": store.next_id("wok_qualification"),
                "锅位编号": self.station_no, "班次": shift,
                "人员": person, "资格状态": "有效",
            })
        wid = store.next_id("withering")
        store.rows("withering").append({
            "id": wid, "status": "已确认", "pending": False, "abnormal": False,
            "登记编号": f"WITH-H{wid}", "批次号": f"BATCH-HTTP-{wid}",
            "鲜叶重量": "100", "失水率": "30", "产出重量": 70.0,
        })
        self.withering_id = wid

    def _call(self, method: str, path: str, body: dict | None = None):
        return asyncio.run(asgi_call(method, path, body))

    def test_full_http_flow_and_route_precedence(self):
        # 固定前缀路由不被 /api/{module} 动态资源路由截获
        status, payload = self._call("GET", "/api/wok/stations")
        self.assertEqual(status, 200, payload)
        self.assertTrue(any(s["锅位编号"] == self.station_no for s in payload["items"]))

        # 运营概览不包含内部锅班表
        status, overview = self._call("GET", "/api/overview")
        self.assertEqual(status, 200)
        names = [m["name"] for m in overview["modules"]]
        self.assertEqual(len(names), 18)
        self.assertNotIn("wok_station", names)

        # 签发
        status, payload = self._call("POST", "/api/wok/tickets", {"values": {
            "锅位编号": self.station_no, "班次": "甲班", "持签人员": "甲班锅工A",
            "萎凋记录ID": self.withering_id,
        }})
        self.assertEqual(status, 200, payload)
        ticket_no = payload["entry"]["接手签号"]

        # 无资格签发 -> 400
        status, payload = self._call("POST", "/api/wok/tickets", {"values": {
            "锅位编号": self.station_no, "班次": "甲班", "持签人员": "乙班锅工B",
            "萎凋记录ID": self.withering_id,
        }})
        self.assertEqual(status, 400)

        # 受理
        status, payload = self._call("POST", "/api/wok/intakes", {
            "values": {"接手签号": ticket_no, "验收人员": "甲班锅工A"},
            "request_id": "HTTP-ACCEPT-1",
        })
        self.assertEqual(status, 200, payload)
        intake_no = payload["entry"]["受理号"]
        intake_id = payload["entry"]["id"]

        # 回查：继续办结
        status, payload = self._call("GET", f"/api/wok/requests/{intake_no}")
        self.assertEqual(status, 200)
        self.assertEqual(payload["detail"]["结论"], "继续办结")

        # 未签清恢复 -> 400
        status, payload = self._call("POST", f"/api/wok/requests/{intake_no}/resume", {
            "经手人": "乙班锅工B",
        })
        self.assertEqual(status, 400)

        # 签清转手
        status, payload = self._call("POST", f"/api/wok/intakes/{intake_id}/transfer", {
            "移交人": "甲班锅工A", "接交人": "乙班锅工B",
            "移交人签认": "甲", "接交人签认": "乙",
        })
        self.assertEqual(status, 200, payload)

        # 回查：已有接续人
        status, payload = self._call("GET", f"/api/wok/requests/{intake_no}")
        self.assertEqual(payload["detail"]["结论"], "已有接续人")

        # 恢复办结
        status, payload = self._call("POST", f"/api/wok/requests/{intake_no}/resume", {
            "经手人": "乙班锅工B", "request_id": "HTTP-RESUME-1",
            "values": {"锅温设定": "250", "杀青时长": "11", "投叶量": "70", "失重率": "10"},
        })
        self.assertEqual(status, 200, payload)
        self.assertEqual(payload["entry"]["状态"], "已办结")

        # 重复办结 -> 400
        status, payload = self._call("POST", f"/api/wok/requests/{intake_no}/resume", {
            "经手人": "乙班锅工B", "request_id": "HTTP-RESUME-2",
        })
        self.assertEqual(status, 400)

        # 送料清单只扣一次
        status, payload = self._call("GET", "/api/wok/feed-list")
        row = next(r for r in payload["items"] if r["萎凋记录ID"] == self.withering_id)
        self.assertEqual(row["投料状态"], "已投料")
        self.assertEqual(row["投料受理号"], intake_no)
        self.assertEqual(row["投料人员"], "乙班锅工B")

    def test_unknown_request_no_returns_404(self):
        status, _ = self._call("GET", "/api/wok/requests/NO-SUCH-NO")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
