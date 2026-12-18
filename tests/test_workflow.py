"""所有案例均为虚构。每次测试独立使用临时库，不会打开工作目录中的历史库。"""

import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

tmp = tempfile.TemporaryDirectory()
os.environ.update(DEMO="1", DATA_DIR=tmp.name)
import app as service  # noqa: E402
from imports import ONLINE, number, parse  # noqa: E402
from reports import FIELDS, blank, export, workbook  # noqa: E402

DAY = "2026-01-20"
HEAD = {"X-Report": "1"}


class Flow(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        service.ROOT = Path(self.folder.name)
        self.c = service.app.test_client()
        self.role("ticket")

    def role(self, r):
        self.assertEqual(
            200, self.c.post("/api/login", json=dict(role=r), headers=HEAD).status_code
        )

    def read(self, day=DAY):
        return self.c.get("/api/day/" + day).json

    def act(self, d, act="save", status=200, **more):
        payload = {k: d[k] for k in ("day", "ver", "ops", "admin", "ticket") if k in d}
        r = self.c.post("/api/action", json=dict(payload, act=act, **more), headers=HEAD)
        self.assertEqual(status, r.status_code, r.json.get("error"))
        return r.json

    def samples(self):
        b = self.c.get("/api/samples?day=" + DAY)
        z = zipfile.ZipFile(io.BytesIO(b.data))
        return {k: z.read(k) for k in z.namelist()}

    def upload(self, files, status=200, mode="commit", day=DAY, **opts):
        data = {
            "day": day,
            "from": day,
            "to": day,
            "ver": self.read(day).get("ver", 0),
            "mode": mode,
            "opts": json.dumps(dict(agree=True, **opts)),
            "files": [(io.BytesIO(v), k) for k, v in files.items()],
        }
        r = self.c.post("/api/import", data=data, headers=HEAD)
        self.assertEqual(status, r.status_code, r.json.get("error"))
        return r.json

    def base(self):
        d = self.upload(self.samples())
        self.assertEqual(d["calc"]["online"], 17500)
        self.assertEqual(d["calc"]["onlineQty"], 3)
        self.assertEqual(d["calc"]["scatter"], 23500)
        self.assertEqual(d["calc"]["gate"], 8)
        t = d["ticket"]
        t.update(
            onlineChecked=True,
            teamChecked=True,
            receptionChecked=True,
            teams=[dict(name="A", people=4, amount=200)],
        )
        for s in t["shops"]:
            s["amount"] = "40" if s["name"] == "小火车" else "0"
        d = self.act(d)
        self.assertEqual(47500, d["calc"]["total"])
        return d

    def test_handoff_return_lock_and_export(self):
        d = self.base()
        self.role("ops")
        self.act(d, status=403)
        self.role("ticket")
        d = self.act(d, "send")
        self.act(d, status=403)
        self.role("leader")
        self.assertTrue(self.read()["hidden"])
        self.role("ops")
        d["ops"].update(weather="小雨", group="4", visitor="4")
        d = self.act(d, "back", reason="请核对")
        self.role("ticket")
        d = self.act(d, "send")
        self.assertEqual("小雨", d["ops"]["weather"])
        self.role("ops")
        d["ops"]["gate"] = "9"
        self.act(d, "send", 400)
        d["ops"]["gate"] = "8"
        d = self.act(d, "send")
        self.role("leader")
        ref = workbook([("参考", [["日期", "总销售额（元）"], [DAY, 478]])])
        out = self.c.post(
            "/api/reference",
            data={"day": DAY, "file": (io.BytesIO(ref), "参考.xlsx")},
            headers=HEAD,
        )
        self.assertEqual(300, out.json["diff"])
        d["admin"].update(memo="已核对", source="汇总表", reference="475")
        d = self.act(d, "send")
        self.assertEqual(3, d["stage"])
        self.act(d, status=409)
        self.assertEqual(47500, d["calc"]["total"])
        self.role("leader")
        self.assertNotIn("rows", self.read())
        xlsx = self.c.get("/api/export?from=" + DAY + "&to=" + DAY)
        w = load_workbook(io.BytesIO(xlsx.data))
        self.assertEqual(
            w.sheetnames,
            [
                "经营汇总",
                "景区日销售分析表",
                "闸机校验",
                "线上散客",
                "线下散客",
                "团队旅行社",
                "团队接待",
            ],
        )
        a, b = list(w.worksheets[1].values)
        self.assertEqual(list(a), FIELDS)
        self.assertEqual(b[16], 475)
        self.assertEqual(
            "8", self.c.get("/api/period?from=" + DAY + "&to=" + DAY).json["days"][0]["gate"]
        )
        self.assertEqual(8, b[5])

    def test_visit_475_555(self):
        d = self.base()
        d["ticket"]["visits"] = [dict(name="商务 A", people="2", amount="80", mode="pending")]
        d = self.act(d)
        self.assertEqual(8000, d["calc"]["pending"])
        self.act(d, "send", 400)
        for k, expected in [("included", 47500), ("team", 55500), ("offline", 55500)]:
            d["ticket"]["visits"][0]["mode"] = k
            d = self.act(d)
            self.assertEqual(expected, d["calc"]["total"])

    def test_duplicate_and_overlap(self):
        d = self.base()
        old = self.samples()["美团.xlsx"]
        new = workbook(
            [
                (
                    "表",
                    [
                        ["美团订单号", "时间", "产品名称", "张数", "总销售"],
                        ["mt1", DAY, "成人票", 1, 55],
                        ["mt2", DAY, "成人票", 1, 55],
                    ],
                )
            ]
        )
        d = self.upload({"改名.xlsx": old, "交叠.xlsx": new})
        self.assertEqual(d["calc"]["total"], 53000)
        self.assertEqual(d["files"][-1]["repeat"], 1)
        self.assertFalse(d["ticket"]["onlineChecked"])
        d = self.act(d, "remove", fp=d["files"][-1]["fp"])
        self.assertEqual(d["calc"]["total"], 47500)

    def test_review_and_mapping(self):
        data = workbook(
            [
                (
                    "核销",
                    [
                        ["美团订单号", "时间", "产品名称", "张数", "总销售", "应付金额"],
                        ["demo", DAY, "新款特惠", 1, 60, 57],
                    ],
                )
            ]
        )
        files = {"票务.xlsx": data}
        p = self.upload(files, mode="preview")
        self.assertEqual(p["pending"], 1)
        self.upload(files, status=400)
        fp = p["files"][0]["fp"]
        d = self.upload(files, review={fp + "-2": "其他"}, field={fp: "应付金额"})
        self.assertEqual(d["calc"]["online"], 5700)
        self.assertEqual(d["rows"][0]["group"], "其他")
        self.upload({"坏.xlsx": b"badfile"}, status=400)
        bad = workbook(
            [("缺列", [["美团订单号", "时间", "产品名称", "张数"], ["mt", DAY, "成人票", 1]])]
        )
        self.upload({"缺列.xlsx": bad}, status=400)

    def test_period_refund_and_sign(self):
        self.base()
        day = "2026-01-21"
        refund = workbook(
            [
                (
                    "退款",
                    [
                        ["退款流水号", "来源平台", "退款时间", "票名", "退票数", "退款金额"],
                        ["A", "美团", day, "成人票", 1, -55],
                    ],
                )
            ]
        )
        d = self.upload({"退.xlsx": refund}, day=day)
        self.assertEqual(d["calc"]["online"], -5500)
        self.assertEqual(self.read()["calc"]["total"], 47500)
        p = self.upload({"退.xlsx": refund}, mode="period", day=day)
        self.assertEqual(-5500, p["result"][0]["diff"])
        self.assertEqual(d["ver"], self.read(day)["ver"])
        other = workbook(
            [
                (
                    "退",
                    [
                        ["订单商品", "退款时间", "退款类型", "退款ID", "订单实收金额"],
                        ["成人票", day, "部分退款", "x", -4.2],
                    ],
                )
            ]
        )
        row = parse(other, "负向.xlsx")["rows"][0]
        self.assertEqual((0, -420), (row["qty"], row["amount"]))

    def test_three_roles(self):
        self.assertEqual(
            self.c.get("/api/session").json["roles"],
            {"ticket": "客服主管", "ops": "综管主任", "leader": "业务领导"},
        )
        for key in ["shop", "admin"]:
            self.assertEqual(
                self.c.post("/api/login", json={"role": key}, headers=HEAD).status_code, 400
            )
        d = self.read()
        self.act(d, "shop", 400, amount="0")
        with self.c.session_transaction() as sess:
            sess["role"] = "admin"
        self.assertEqual(401, self.c.get("/api/day/" + DAY).status_code)

    def test_zero_and_concurrency(self):
        d = self.read()
        current = self.read()
        current["ticket"]["shops"][2]["amount"] = "0"
        self.act(current)
        self.act(d, status=409)
        d = self.read()
        self.assertEqual(0, float(d["ticket"]["shops"][2]["amount"]))
        self.assertNotIn("待报 · 小火车", d["calc"]["issues"])
        self.assertIn("待报 · 商店", d["calc"]["issues"])
        d["ticket"]["shops"][1]["paused"] = True
        d = self.act(d)
        self.assertNotIn("待报 · 商店", d["calc"]["issues"])

    def test_gate_and_return(self):
        d = self.base()
        fp = next(f["fp"] for f in d["files"] if f["kind"] == "闸机")
        d = self.act(d, "remove", fp=fp)
        t = d["ticket"]
        t.update(onlineChecked=True, gateInput="8")
        self.act(d, "send", 400)
        t["gateSource"] = "闸机凭证-01"
        d = self.act(d, "send")
        self.role("ops")
        d["ops"].update(weather="晴", visitor="4", group="4", gate="7", reason="差异已说明")
        self.act(d, "send", 400)
        d["ops"]["gate"] = "8"
        d = self.act(d, "send")
        self.role("leader")
        report = self.read()
        self.assertNotIn("rows", report)
        self.assertEqual(report["calc"]["check"]["diff"], 0)
        d = self.act(report, "back", reason="复核人次")
        self.assertTrue(d["hidden"])
        self.role("ops")
        self.assertEqual(self.read()["returned"], "复核人次")

    def test_monthly_categories_and_cross_day(self):
        d = self.base()
        d["ticket"]["visits"] = [
            dict(name="接待一", people="2", amount="80", mode="team"),
            dict(name="接待二", people="1", amount="20", mode="included"),
        ]
        d = self.act(d, "send")
        self.role("ops")
        d["ops"].update(weather="晴", visitor="4", group="4", gate="8")
        d = self.act(d, "send")
        self.role("leader")
        d["admin"]["memo"] = "核准"
        self.act(d, "send")
        out = self.c.get("/api/period?from=" + DAY + "&to=" + DAY).json["summary"]
        self.assertEqual([x["amount"] for x in out["items"]], [17500, 6000, 20000, 8000])
        self.assertEqual(out["items"][-1]["registered"], 10000)
        self.assertEqual(out["invalid"], [])
        export = self.c.get("/api/export?period=1&from=" + DAY + "&to=" + DAY)
        w = load_workbook(io.BytesIO(export.data))
        self.assertEqual(w["团队接待"]["F4"].value, 80)
        self.assertEqual(w["闸机校验"]["F2"].value, "一致")
        self.role("ops")
        d = self.read()
        from copy import deepcopy

        e = deepcopy(d)
        d["ops"]["gate"] = "7"
        e["day"] = "2026-01-21"
        e["ops"]["gate"] = "9"
        with service.app.app_context():
            service.write(d)
            service.write(e)
            service.db().commit()
        out = self.c.get("/api/period?from=" + DAY + "&to=" + e["day"]).json["summary"]
        self.assertEqual(out["entered"], out["machine"])
        self.assertEqual(out["invalid"], [DAY, e["day"]])
        self.assertEqual(
            409, self.c.get("/api/export?period=1&from=" + DAY + "&to=" + e["day"]).status_code
        )

    def test_seven_channels(self):
        """同一流水号跨渠道保留，各平台分别使用预期日期与计收列。"""
        examples = {
            "美团": (
                ["美团订单号", "时间", "产品名称", "张数", "总销售", "应付金额"],
                ["id", DAY, "成人票", 1, 99, 11],
            ),
            "抖音": (
                ["核销ID", "核销时间", "订单商品", "商家应得", "用户实付金额"],
                ["id", DAY, "成人票", 12, 99],
            ),
            "携程": (
                ["订单号", "使用日期", "产品名称", "核销份数", "总底价", "总卖价"],
                ["id", DAY, "成人票", 1, 13, 99],
            ),
            "同程": (
                ["第三方流水号", "取票时间", "产品名称", "取票数", "结算金额", "销售总金额"],
                ["id", DAY, "成人票", 1, 14, 99],
            ),
            "i永联": (
                ["订单号", "核销日期", "产品名称", "核销数量", "预计到账", "总销售", "订单状态"],
                ["id", DAY, "成人票", 1, 15, 99, "已核销"],
            ),
            "天天鲜": (
                ["单据编号", "核销/送达时间", "商品名称", "数量", "实际金额"],
                ["id", DAY, "成人票", 1, 16],
            ),
            "张家港文商旅": (
                ["订单号", "扫码时间", "产品", "扫码类型", "金额"],
                ["id", DAY, "成人票", "核销", 17],
            ),
        }
        self.assertCountEqual(examples, ONLINE)
        files = {
            f"示例{i}.xlsx": workbook([("明细", [head, row])])
            for i, (head, row) in enumerate(examples.values())
        }
        result = self.upload(files)["calc"]
        self.assertEqual(
            {k: v["amount"] for k, v in result["channels"].items()},
            {k: i * 100 for i, k in enumerate(examples, 11)},
        )
        self.assertEqual((result["onlineQty"], result["online"]), (7, 9800))

    def test_review_uses_session_ticket_types(self):
        data = workbook(
            [
                (
                    "明细",
                    [
                        ["美团订单号", "时间", "产品名称", "张数", "应付金额"],
                        ["demo", DAY, "新票种", 1, 50],
                    ],
                )
            ]
        )
        files = {"示例.xlsx": data}
        key = self.upload(files, mode="preview")["files"][0]["fp"] + "-2"
        self.assertEqual(self.read()["ver"], 0)
        for ticket_type in self.c.get("/api/session").json["ticketTypes"]:
            with self.subTest(ticket_type=ticket_type):
                row = self.upload(files, mode="preview", review={key: ticket_type})["rows"][0]
                self.assertEqual(row["group"], ticket_type)
                self.assertTrue(row["reviewed"])

    def test_assist_only_sends_totals_and_never_saves(self):
        d = self.act(self.base(), "send")
        payload = dict(day=DAY, ver=d["ver"])
        self.role("ops")
        with (
            patch.dict(
                os.environ, AI_URL="https://example.invalid/chat", AI_KEY="test", AI_MODEL="mock"
            ),
            patch("urllib.request.urlopen") as request,
        ):
            request.return_value.__enter__.return_value.read.return_value = json.dumps(
                {"choices": [{"message": {"content": "待审核的简报"}}]}
            ).encode()
            result = self.c.post("/api/assist", json=payload, headers=HEAD)
            self.assertEqual(result.json, {"summary": "待审核的简报"})
            body = json.loads(request.call_args.args[0].data)
            self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])
            self.assertEqual(
                json.loads(body["messages"][1]["content"]),
                {
                    "销售额": 475,
                    "散客": 235,
                    "线上": 175,
                    "线下": 60,
                    "团队": 200,
                    "二销": 40,
                    "退款": 0,
                },
            )
            request.side_effect = TimeoutError()
            self.assertEqual(
                self.c.post("/api/assist", json=payload, headers=HEAD).status_code, 502
            )
        after = self.read()
        self.assertEqual(after["ver"], d["ver"])
        self.assertEqual(after["ops"]["summary"], "")
        self.assertIn("475.00", after["brief"])

    def test_header_and_zero(self):
        self.assertEqual(400, self.c.post("/api/action", json={}).status_code)
        self.assertEqual(3, number("0.03", True))
        with self.assertRaises(ValueError):
            number("1.001", True)
        with self.assertRaises(ValueError):
            number("", True)
        site = workbook(
            [
                (
                    "售票",
                    [
                        ["销售日期:" + DAY],
                        ["散/团队", "票型", "数量", "金额"],
                        ["散客", "成人票", None, None],
                        ["团队", "成人票", 1, 90],
                    ],
                )
            ]
        )
        f = parse(site, "现场.xlsx")
        self.assertEqual((0, 0), (len(f["errors"]), len(f["rows"])))
        d = blank(DAY)
        d["ops"]["summary"] = "=1+1"
        self.assertEqual(load_workbook(io.BytesIO(export([d], False))).active["J2"].data_type, "s")


if __name__ == "__main__":
    unittest.main()
