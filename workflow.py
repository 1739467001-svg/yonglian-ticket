"""岗位权限、闸机校验和分类报表。界面、导出与提交使用同一组规则。"""

from imports import number

ROLES = {"ticket": "客服主管", "ops": "综管主任", "leader": "业务领导"}
LEGACY = {"admin": "原终审岗", "shop": "原项目经办"}
OWNERS = ("ticket", "ops", "leader", None)
STAGES = ["客服填报", "综管复核", "领导终审", "已归档"]
TASKS = ["提交综管主任", "提交业务领导", "通过并归档"]
CATEGORIES = ("线上散客", "线下散客", "团队旅行社", "团队接待")


def visible(role, stage):
    return role in ROLES and (role != "leader" or stage >= 2)


def gate_record(d):
    rows = [r for r in d["rows"] if r["channel"] == "闸机"]
    t = d["ticket"]
    if rows:
        return sum(x["qty"] for x in rows), "闸机原表"
    if t.get("gateInput") not in ("", None) and t.get("gateSource", "").strip():
        return number(t["gateInput"]), "凭证补录"
    if d["sample"] and d["ver"] == 1 and "gateInput" not in t:
        # 只兼容旧版未操作过的六条模拟归档与当天模拟草稿。
        return int(d["ops"]["gate"] or 421), "模拟闸机"
    return None, "待补凭证"


def checkpoint(d):
    machine, origin = gate_record(d)
    entered = d["ops"].get("gate")
    observed = int(entered) if entered not in ("", None) else None
    diff = observed - machine if observed is not None and machine is not None else None
    status = (
        "待补闸机"
        if machine is None
        else "待综管确认"
        if observed is None
        else "一致"
        if diff == 0
        else "人数不符"
    )
    return dict(machine=machine, origin=origin, entered=observed, diff=diff, status=status)


def verify(d):
    point = checkpoint(d)
    if point["machine"] is None:
        raise ValueError("请导入闸机原表，或据闸机凭证补录人数与来源")
    if d["stage"] >= 1 and point["diff"] != 0:
        raise ValueError("日报入园人数必须与闸机一致，请核对或退回更正")


def breakdown(d, c):
    t = d["ticket"]

    def amount(r):
        return number(r["amount"] or "0", True)

    visits = t["visits"]
    inc = sum(amount(r) for r in visits if r["mode"] in ("team", "offline"))
    team = sum(amount(r) for r in t["teams"])
    offline = c["offline"] - sum(amount(r) for r in visits if r["mode"] == "offline")
    values = [
        dict(amount=c["online"], qty=c["onlineQty"], unit="份"),
        dict(amount=offline, qty=c["offlineQty"], unit="张"),
        dict(amount=team, qty=len(t["teams"]), unit="批"),
        dict(amount=inc, qty=len(visits), unit="批", registered=c["visit"]),
    ]
    return [dict(name=k, **v) for k, v in zip(CATEGORIES, values)]


def archive_summary(ds, calculate):
    totals = [
        dict(name=k, amount=0, qty=0, unit=u, registered=0)
        for k, u in zip(CATEGORIES, ["份", "张", "批", "批"])
    ]
    gates = []
    extra = 0
    for d in ds:
        if d["stage"] != 3:
            continue
        c = calculate(d)
        point = checkpoint(d)
        gates.append(dict(day=d["day"], **point))
        extra += c["extra"]
        for dst, src in zip(totals, breakdown(d, c)):
            dst["amount"] += src["amount"]
            dst["qty"] += src["qty"] or 0
            dst["registered"] += src.get("registered", 0)
    return dict(
        items=totals,
        days=gates,
        extra=extra,
        invalid=[p["day"] for p in gates if p["diff"] != 0],
        machine=sum(p["machine"] for p in gates)
        if gates and all(p["machine"] is not None for p in gates)
        else None,
        entered=sum(p["entered"] for p in gates)
        if gates and all(p["entered"] is not None for p in gates)
        else None,
    )


def monthly_sheets(ds, calculate, detail):
    """四类金额互斥。接待单独展示登记与独立计收，已含接待仅留痕。"""
    audit = [["日期", "闸机来源", "闸机人次", "日报入园人次", "差额（人次）", "校验"]]
    sheets = [
        [["日期", "渠道", "净票量（份）", "已扣退款（元）", "净额（元）", "依据"]],
        [["日期", "线下张数", "线下散客（元）", "依据"]],
        [["日期", "批次", "人数", "团队实收（元）"]],
        [["日期", "批次", "人数", "登记金额（元）", "归属", "独立计收（元）"]],
    ]
    for d in ds:
        day = d["day"]
        c = calculate(d)
        groups = breakdown(d, c)
        g = checkpoint(d)
        audit.append([day, g["origin"], g["machine"], g["entered"], g["diff"], g["status"]])
        for k, v in c["channels"].items():
            sheets[0].append(
                [day, k, v["qty"], v["refund"] / 100, v["amount"] / 100, "日报口径，需整期重导复核"]
            )
        sheets[1].append(
            [
                day,
                c["offlineQty"],
                groups[1]["amount"] / 100,
                "现场出票" if c["imported"] else "客服填报",
            ]
        )
        for i, k in enumerate(["teams", "visits"], 2):
            for n, r in enumerate(d["ticket"][k], 1):
                val = number(r["amount"], True) / 100 if r["amount"] else None
                row = [
                    day,
                    r["name"] if detail else "批次 " + str(n),
                    int(r["people"]) if r["people"] else None,
                    val,
                ]
                if k == "visits":
                    row.extend(
                        [
                            {
                                "team": "独立入团队",
                                "offline": "独立入线下",
                                "included": "其他已含",
                                "pending": "待核",
                            }[r["mode"]],
                            val if r["mode"] in ("team", "offline") else 0,
                        ]
                    )
                sheets[i].append(row)
    for rows, amounts in zip(sheets, [[2, 3, 4], [1, 2], [2, 3], [2, 3, 5]]):
        if len(rows) > 1:
            rows.append(
                ["合计"]
                + [
                    round(sum(row[j] or 0 for row in rows[1:]), 2) if j in amounts else None
                    for j in range(1, len(rows[0]))
                ]
            )
    if len(ds) > 1:
        roll = archive_summary(ds, calculate)
        audit.append(
            [
                "合计",
                "逐日核验",
                roll["machine"],
                roll["entered"],
                None,
                "存在未通过日" if roll["invalid"] else "一致",
            ]
        )
    return [("闸机校验", audit)] + list(zip(CATEGORIES, sheets))
