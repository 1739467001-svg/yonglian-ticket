import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from imports import clean, digest, number, ticket_facts
from workflow import LEGACY, ROLES, STAGES, gate_record, monthly_sheets

SHOPS = ["作坊街", "商店", "小火车", "田野厨房", "研学", "永瓷"]
FIELDS = "日期 天气情况 星期 散客人数 团队人数 入园人数 团队门票销售额（元） 散客门票销售额（元） 门票销售额（元） 作坊街销售额（元） 商店销售额（元） 小火车销售额（元） 田野厨房销售额（元） 研学销售额 永瓷销售额（元） 二销销售总额 总销售额（元） 备注".split()


def blank(day):
    return dict(
        day=day,
        ver=0,
        stage=0,
        rows=[],
        logs=[],
        files=[],
        returned="",
        sample=False,
        ticket=dict(
            offline="",
            offlineQty="",
            gateInput="",
            gateSource="",
            onlineChecked=False,
            teamChecked=False,
            receptionChecked=False,
            teams=[],
            visits=[],
            shops=[dict(name=k, amount="", paused=False) for k in SHOPS],
            note="",
        ),
        ops=dict(weather="", visitor="", group="", gate="", reason="", summary=""),
        admin=dict(source="", memo="", reference=""),
    )


def money(v):
    return f"{v / 100:,.2f}"


def validate(t):
    def string(x, n=500):
        if not isinstance(x, str) or len(x) > n:
            raise ValueError("文本格式或长度有误")
        return x.strip()

    def num(s, c=True):
        s = clean(s)
        if s:
            number(s, c)
        return s

    out = dict(
        offline=num(t["offline"]),
        offlineQty=num(t["offlineQty"], False),
        gateInput=num(t.get("gateInput", ""), False),
        gateSource=string(t.get("gateSource", ""), 160),
        note=string(t["note"]),
        teams=[],
        visits=[],
        shops=[],
    )
    for k in ["teamChecked", "receptionChecked", "onlineChecked"]:
        out[k] = t.get(k) is True
    for k in ("teams", "visits", "shops"):
        names = []
        if not isinstance(t[k], list) or len(t[k]) > 100:
            raise ValueError("每类最多 100 条")
        for row in t[k]:
            name = string(row["name"], 60)
            if not name or (k == "shops" and name in names):
                raise ValueError("项目或批次须填写名称，项目名不可重复")
            names.append(name)
            item = dict(name=name, amount=num(row["amount"]))
            if k == "shops":
                item["paused"] = row.get("paused") is True
                if item["paused"]:
                    item["amount"] = ""
            else:
                item["people"] = num(row["people"], False)
            if k == "visits":
                if row["mode"] not in ["pending", "included", "team", "offline"]:
                    raise ValueError("接待归属无效")
                item["mode"] = row["mode"]
            out[k].append(item)
    if not out["shops"]:
        raise ValueError("请至少保留一个二销项目")
    return out


def calc(d):
    t = d["ticket"]
    rows = d["rows"]
    offline = [r for r in rows if r["channel"] == "现场出票"]
    gate, origin = gate_record(d)
    online = [r for r in rows if r["channel"] not in ("现场出票", "闸机")]
    issues = []

    def amt(r):
        return number(r["amount"] or "0", True)

    def total(lines):
        return sum(r["amount"] for r in lines)

    def count(lines):
        return sum(r["qty"] for r in lines)

    if gate is None:
        issues.append("补齐闸机人数与凭证")
    if not t["onlineChecked"]:
        issues.append("确认线上渠道已收齐")
    if not offline and (not t["offline"] or not t["offlineQty"]):
        issues.append("补齐线下散客金额和张数")
    if not t["teamChecked"]:
        issues.append("核对团队批次")
    if not t["receptionChecked"]:
        issues.append("核对接待批次")
    for r in t["visits"] + t["teams"]:
        if not r["amount"] or not r["people"]:
            issues.append("补齐人数和金额 · " + r["name"])
        if r.get("mode") == "pending":
            issues.append("确认接待归属 · " + r["name"])
    for r in t["shops"]:
        if not r["paused"] and not r["amount"]:
            issues.append("待报 · " + r["name"])

    def visit(mode):
        return sum(amt(r) for r in t["visits"] if r["mode"] == mode)

    off = (total(offline) if offline else number(t["offline"] or "0", True)) + visit("offline")
    team = sum(map(amt, t["teams"])) + visit("team")
    extra = sum(amt(r) for r in t["shops"] if not r["paused"])
    scatter = off + total(online)
    channels = {}
    for r in online:
        info = channels.setdefault(r["channel"], dict(amount=0, qty=0, refund=0))
        info["amount"] += r["amount"]
        info["qty"] += r["qty"]
        if r["refund"]:
            info["refund"] += r["amount"]
    return dict(
        online=total(online),
        onlineQty=count(online),
        offline=off,
        imported=bool(offline),
        offlineQty=(
            count(offline)
            if offline
            else (number(t["offlineQty"], False) if t["offlineQty"] else None)
        ),
        gate=gate,
        gateOrigin=origin,
        channels=channels,
        scatter=scatter,
        team=team,
        extra=extra,
        total=scatter + team + extra,
        issues=issues,
        visit=sum(map(amt, t["visits"])),
        pending=visit("pending"),
        refund=sum(r["amount"] for r in online if r["refund"]),
    )


def week(day):
    return "星期" + "一二三四五六日"[date.fromisoformat(day).weekday()]


def brief(d):
    c = calc(d)
    o = d["ops"]
    gate = o["gate"] or (str(c["gate"]) if c["gate"] is not None else "待核")
    return (
        f"{d['day']} {week(d['day'])}，{o['weather'] or '天气待补'}，入园 {gate} 人次。"
        f"经营销售额 {money(c['total'])} 元，其中散客 {money(c['scatter'])} 元"
        f"（线上 {money(c['online'])} 元，线下 {money(c['offline'])} 元），团队 {money(c['team'])} 元，"
        f"二销 {money(c['extra'])} 元。接待 {len(d['ticket']['visits'])} 批，按核定归属统计。"
    )


def mapped(d):
    c = calc(d)
    o = d["ops"]
    shops = {
        r["name"]: None if r["paused"] or not r["amount"] else number(r["amount"], True) / 100
        for r in d["ticket"]["shops"]
    }
    other = [f"{k} {v} 元" for k, v in shops.items() if k not in SHOPS and v is not None]
    note = " / ".join(
        filter(
            None,
            [
                "模拟数据" if d["sample"] or d.get("training") else "",
                d["ticket"]["note"],
                o["reason"],
                *other,
                d["admin"]["memo"],
            ],
        )
    )
    return [
        d["day"],
        o["weather"],
        week(d["day"]),
        *[int(o[k]) if o[k] else None for k in ["visitor", "group", "gate"]],
        c["team"] / 100,
        c["scatter"] / 100,
        (c["team"] + c["scatter"]) / 100,
        *[shops.get(k) for k in SHOPS],
        c["extra"] / 100,
        c["total"] / 100,
        note,
    ]


def workbook(tables):
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in tables:
        ws = wb.create_sheet(title)
        for i, row in enumerate(rows, 1):
            for j, v in enumerate(row, 1):
                cell = ws.cell(i, j, v)
                if isinstance(v, str):
                    cell.data_type = "s"
                if i == 1:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="145647")
                if isinstance(v, float):
                    cell.number_format = "#,##0.00;[Red]-#,##0.00"
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                col = ws.column_dimensions[get_column_letter(j)]
                col.width = max(col.width, min(len(str(v)) * 2 + 4, 52), 15)
            ws.row_dimensions[i].height = (
                30 if i == 1 else min(190, 23 + 19 * (max(map(lambda x: len(str(x)), row)) // 23))
            )
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export(ds, detail):
    summary = [
        [
            "日期",
            "进度",
            "线上散客",
            "线下散客",
            "散客合计",
            "团队",
            "二销",
            "经营销售额",
            "入园人次",
            "综管简报",
            "参考资料",
            "参考金额（不叠加）",
            "审核说明",
        ]
    ]
    lines = [
        [
            "日期",
            "渠道",
            "票类",
            "原始票名",
            "数量",
            "金额（元）",
            "金额列",
            "来源文件",
            "工作表",
            "行号",
            "其他候选列",
            "营业日取值列",
            "票面价",
            "提前一天价",
            "按票型折算人次",
        ]
    ]
    manual = [["日期", "类型", "批次或项目", "人数或张数", "金额（元）", "归属或状态"]]
    trail = [["日期", "时间", "角色", "动作", "附注"]]
    for d in ds:
        c = calc(d)
        a = d["admin"]
        summary.append(
            [
                d["day"],
                STAGES[d["stage"]] + (" · 模拟" if d["sample"] or d.get("training") else ""),
                *[c[k] / 100 for k in ("online", "offline", "scatter", "team", "extra", "total")],
                int(d["ops"]["gate"]) if d["ops"]["gate"] else None,
                d["ops"]["summary"],
                a["source"],
                number(a["reference"], True) / 100 if a["reference"] else None,
                a["memo"],
            ]
        )
        if detail:
            for r in d["rows"]:
                lines.append(
                    [
                        d["day"],
                        r["channel"],
                        r["group"],
                        r["name"],
                        r["qty"],
                        None if r["channel"] == "闸机" else r["amount"] / 100,
                        r["field"],
                        r["file"],
                        r["sheet"],
                        r["line"],
                        str(r.get("amounts", {})),
                        r.get("dateField", ""),
                        *(
                            [None, None, None]
                            if r["channel"] == "闸机"
                            else [
                                r.get(k, ticket_facts(r)[k]) for k in ("face", "advance", "persons")
                            ]
                        ),
                    ]
                )
            t = d["ticket"]
            if not c["imported"]:
                manual.append(
                    [
                        d["day"],
                        "线下",
                        "现场售票",
                        t["offlineQty"],
                        number(t["offline"], True) / 100 if t["offline"] else None,
                        "手填",
                    ]
                )
            for k, label in [("shops", "二销"), ("teams", "团队"), ("visits", "接待")]:
                for r in t[k]:
                    manual.append(
                        [
                            d["day"],
                            label,
                            r["name"],
                            r.get("people"),
                            number(r["amount"], True) / 100 if r["amount"] else None,
                            {
                                "pending": "待核",
                                "included": "已包含",
                                "offline": "新增线下",
                                "team": "新增团队",
                            }.get(
                                r.get("mode"),
                                "停业" if r.get("paused") else "已报" if r["amount"] else "未报",
                            ),
                        ]
                    )
            trail.extend(
                [
                    [
                        d["day"],
                        r["time"],
                        ROLES.get(r["role"], LEGACY.get(r["role"], "历史岗位")),
                        r["action"],
                        r["note"],
                    ]
                    for r in d["logs"]
                ]
            )
    if len(ds) > 1:
        summary.append(
            [
                "合计",
                str(len(ds)) + " 天",
                *[sum(row[j] or 0 for row in summary[1:]) for j in range(2, 9)],
            ]
        )
    return workbook(
        [("经营汇总", summary), ("景区日销售分析表", [FIELDS] + [mapped(d) for d in ds])]
        + monthly_sheets(ds, calc, detail)
        + ([("渠道明细", lines), ("人工补报", manual), ("交接记录", trail)] if detail else [])
    )


def example(day, offset=0):
    d = blank(day)
    d.update(sample=True, ver=1)
    for i, (name, q, price) in enumerate(
        [("抖音", 86, 60), ("美团", 65, 60), ("携程", 32, 60), ("同程", 15, 60), ("i永联", 12, 60)]
    ):
        qty = q + offset * (i + 1) % 21
        d["rows"].append(
            dict(
                channel=name,
                day=day,
                line=2,
                file="演示·" + name + ".xlsx",
                sheet="虚构汇总",
                name="农耕园成人票",
                group="成人票",
                qty=qty,
                amount=qty * price * 100,
                field="模拟销售额",
                key=digest(day + name),
                fp=digest(day + name),
                refund=False,
            )
        )
    t = d["ticket"]
    t.update(
        gateInput=str([421, 437, 453, 469, 485, 480, 475][offset]),
        gateSource="演示闸机凭证",
        offline=str(4380 + offset * 60),
        offlineQty=str(73 + offset),
        onlineChecked=True,
        teamChecked=True,
        receptionChecked=True,
        teams=[
            dict(name="研学团 A", people="96", amount="4800"),
            dict(name="企业团 B", people="42", amount="2100"),
        ],
        visits=[dict(name="商务接待 A", people="6", amount="300", mode="included")],
    )
    for r, v in zip(t["shops"], [1280, 735, 1560, 970, 600, 360]):
        r["amount"] = str(v)
    d["logs"] = [
        dict(time=day + " 16:30", role="ticket", action="载入模拟营业数据", note="仅供演示")
    ]
    if offset:
        v = calc(d)["onlineQty"] + int(t["offlineQty"])
        d.update(stage=3)
        d["ops"].update(weather="晴", visitor=str(v), group="138", gate=str(v + 138))
        d["ops"]["summary"] = brief(d)
        d["admin"]["memo"] = "演示归档"
    return d
