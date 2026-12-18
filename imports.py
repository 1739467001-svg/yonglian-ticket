"""只读解析景区 xlsx。保留经营字段、来源行及摘要，不保存原始订单号或游客资料。"""

import hashlib
import io
import json
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def clean(value):
    return str(value if value is not None else "").strip()


def number(value, money=False, signed=False):
    s = clean(value).replace("￥", "").replace("¥", "").strip()
    if "," in s and not re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        raise ValueError("千位分隔符有误")
    try:
        x = Decimal(s.replace(",", ""))
        if not x.is_finite() or abs(x) > 100000000 or (not signed and x < 0):
            raise ValueError("数值超出范围或方向异常")
        if money:
            x *= 100
        if x != x.to_integral_value():
            raise ValueError("金额最多两位小数，数量须为整数")
        return int(x)
    except (InvalidOperation, OverflowError):
        raise ValueError("数值为空或格式有误") from None


def dayof(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()[:10]
    if isinstance(v, (int, float)) and 20000 < v < 80000:
        return from_excel(v).date().isoformat()
    m = re.search(r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})", clean(v))
    if m:
        try:
            return date(*map(int, m.groups())).isoformat()
        except ValueError:
            pass
    raise ValueError("日期为空或无效")


# 关键列、业务日、票名、计量、候选金额（首个为暂用）、去重标识。金额列在导入时由经办人选择。
RULES = {
    "抖音退款": (
        "订单商品 退款时间",
        "退款时间",
        "订单商品",
        "",
        "订单实收金额 用户实付金额 商家应得",
        "退款ID 核销ID 订单编号",
    ),
    "抖音": (
        "订单商品 核销时间",
        "核销时间",
        "订单商品",
        "",
        "订单实收金额 用户实付金额 商家应得 券售卖金额",
        "核销ID 券码 订单编号",
    ),
    "美团": ("美团订单号", "时间", "产品名称", "张数", "总销售 应付金额", "美团订单号"),
    "携程": (
        "核销份数 产品名称",
        "核销时间",
        "产品名称",
        "核销份数",
        "总卖价 总底价",
        "订单号 供应商订单号",
    ),
    "同程": (
        "取票数 产品名称",
        "取票时间",
        "产品名称",
        "取票数",
        "销售总金额 结算金额",
        "订单流水号 确认码",
    ),
    "i永联": (
        "核销数量 产品名称",
        "核销日期",
        "产品名称",
        "核销数量",
        "总销售 游客实付 预计到账 商家收入",
        "订单号",
    ),
    "天天鲜": ("单据编号 商品名称", "核销/送达时间", "商品名称", "数量", "实际金额", "单据编号"),
    "张家港文商旅": ("扫码类型 产品", "扫码时间", "产品", "", "金额", "订单号"),
    "现场出票": ("散/团队 票型", "", "票型", "数量", "金额", ""),
    "闸机": ("景点名称 票型 人数", "", "票型", "人数", "", ""),
    "标准退款": ("退款流水号 来源平台", "退款时间", "票名", "退票数", "退款金额", "退款流水号"),
}
ONLINE = ["抖音", "美团", "携程", "同程", "i永联", "天天鲜", "张家港文商旅"]


# 本地配置可覆盖示例。仓库不分发景区内部价目表。
catalog_path = Path(__file__).with_name("catalog.json")
if not catalog_path.is_file():
    catalog_path = catalog_path.with_name("catalog.example.json")
CATALOG = json.loads(catalog_path.read_text(encoding="utf-8"))
TEMPLATES = {
    (
        "现场出票"
        if t["platform"] == "offline"
        else "抖音退款"
        if t["direction"] < 0
        else t["platformName"]
    ): t
    for t in CATALOG["templates"]
}


def classify(text, kind=""):
    if text in CATALOG["ticketAlias"]:
        return CATALOG["ticketAlias"][text]
    for rule in CATALOG["ticketRules"]:
        if re.search(rule["pattern"], text):
            return rule["type"]
    return TEMPLATES.get(kind, {}).get("defaultTicketType") or ""


def canonical(group):
    return {
        "成人": "成人票",
        "年卡": "单人年卡",
        "优待": "优待票",
        "亲子": "游乐场亲子票",
        "联票": "游乐场单人票",
    }.get(group, group)


def ticket_facts(r):
    kind = canonical(r["group"])
    factor = CATALOG["personFactor"].get(kind)
    return dict(
        face=CATALOG["priceTable"].get(kind),
        advance=CATALOG["settlePrice"].get(kind),
        persons=(0 if r["refund"] else r["qty"] * factor if factor else None),
    )


def gate_group(title):
    if re.search("抖音|^dy", title, re.I):
        return "抖音"
    return next((q for q in ONLINE if q in title), "现场出票")


def order(cols, candidate):
    return list(dict.fromkeys(cols + candidate.split()))


def parse(raw, filename, override=""):
    origin = dict(file=filename.split("/")[-1][:120], fp=digest(raw))
    if not filename.lower().endswith(".xlsx") or len(raw) > 8 * 1024**2:
        raise ValueError("仅支持不超过 8 MB 的 xlsx")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > 48 * 1024**2 or len(z.infolist()) > 500:
                raise ValueError("工作簿展开后过大")
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        candidates = []
        try:
            for ws in wb.worksheets:
                if ws.sheet_state != "visible":
                    continue
                ws.reset_dimensions()
                it = ws.iter_rows(values_only=True)
                day = ""
                for i, row in enumerate(it, 1):
                    if i > 15:
                        break
                    if len(row) > 300:
                        raise ValueError("列数超过 300")
                    for v in row:
                        if re.search("销售日期|查询日期", clean(v)):
                            day = dayof(v)
                    head = [re.sub(r"\s+", "", clean(v)) for v in row]
                    kind = next(
                        (k for k, a in RULES.items() if set(a[0].split()) <= set(head)), None
                    )
                    if kind:
                        candidates.append(
                            readsheet(
                                dict(origin, sheet=ws.title, kind=kind), day, head, it, i, override
                            )
                        )
                        break
            if len(candidates) != 1:
                raise ValueError(
                    "未识别模板，请核对表头" if not candidates else "有多张匹配的工作表，请拆成单表"
                )
            return candidates[0]
        finally:
            wb.close()
    except ValueError as e:
        if len(str(e)) > 90 or re.search("[a-zA-Z]{5,}", str(e)):
            raise ValueError("文件内容无效，请重新导出 xlsx") from None
        raise
    except Exception:
        raise ValueError("无法读取，检查文件格式、加密状态或日期") from None


def readsheet(meta, day, head, rows, start, override):
    kind = meta["kind"]
    _, dt, pname, qty, opts, ids = RULES[kind]
    # 优先用配置中指定的日期与金额列。缺列时允许核对明示的备选字段。
    mapping = TEMPLATES.get(kind, {}).get("fields", {})

    def aliases(k):
        return mapping.get(k, {}).get("aliases", [])

    dt = next((k for k in order(aliases("visit_time"), dt) if k in head), dt)
    ids = " ".join(order(aliases("row_key"), ids))
    choices = [k for k in order(aliases("net_amount"), opts) if k in head]
    if opts and not choices:
        raise ValueError("缺少金额列 " + opts)
    field = override or (choices[0] if choices else "")
    if field and field not in choices:
        raise ValueError("金额列不在候选范围")
    for k in filter(None, [dt, pname, qty, field]):
        if head.count(k) != 1:
            raise ValueError("必填列缺失或重复 " + k)
    result = dict(
        meta,
        field=field,
        dateField=dt or "表头日期",
        choices=choices,
        rows=[],
        errors=[],
        ignored=0,
    )
    transaction = "正常售票" if "交易类型" not in head else ""
    ticket_kind = ""
    section = ""
    for i, cells in enumerate(rows, start + 1):
        if i > 100000 or len(cells) > 300 or len(result["rows"]) > 10000:
            raise ValueError("单表过大，请按时间分批")
        if not any(clean(v) for v in cells):
            continue
        data = dict(zip(head, cells))

        def get(k, row=data):
            return clean(row.get(k))

        name = get(pname)
        if any(clean(v) in ("合计", "小计", "总计", "汇总") for v in cells[:5]):
            result["ignored"] += 1
            continue
        if kind == "现场出票":
            section = get("散/团队") or section
            transaction = get("交易类型") or transaction
            ticket_kind = get("票种") or ticket_kind
            if (
                section != "散客"
                or transaction != "正常售票"
                or re.search(
                    "退票|赠票|免费|美团|抖音|携程|同程|i永联|天天鲜|文商旅",
                    name + " " + ticket_kind,
                )
                or (not get(qty) and not get(field))
            ):
                result["ignored"] += 1
                continue
        if kind == "天天鲜" and not any([get("单据编号"), name, get(dt)]):
            result["ignored"] += 1
            continue
        current = ""
        try:
            current = dayof(data.get(dt)) if dt else day
            if not current or not name:
                raise ValueError("缺营业日或票名")
            if len(name) > 240:
                raise ValueError("票名过长")
            if kind != "抖音退款" and any(
                get(k) and number(get(k), True, True)
                for k in ("退订数量", "退订份数", "退货数量", "总退款", "退款金额", "退款金额(元)")
                if kind != "标准退款"
            ):
                raise ValueError("混合退订，请先拆分正向和退款流水")
            for k, allowed in [
                ("扫码类型", ["核销"]),
                ("核销状态", ["已核销", "核销成功"]),
                ("商品提货状态", ["已提货"]),
            ]:
                if get(k) and get(k) not in allowed:
                    raise ValueError("非正常核销状态")
            if kind == "i永联" and get("订单状态") not in ("已核销", "已完成"):
                raise ValueError("订单未核销")
            back = kind in ("抖音退款", "标准退款")
            if kind == "现场出票" and get("交易类型") and get("交易类型") != "正常售票":
                raise ValueError("非正常售票请单独核对")
            channel = (
                "抖音" if kind == "抖音退款" else get("来源平台") if kind == "标准退款" else kind
            )
            if kind == "标准退款" and channel not in ONLINE:
                raise ValueError("退款来源未识别")
            q = (
                number(get(qty))
                if qty and not (kind == "现场出票" and not get(qty) and get(field))
                else 1
            )
            if get("退款类型") == "部分退款":
                q = 0
            amount = number(get(field), True, back) if field else 0
            if q == 0 and amount and not back:
                raise ValueError("有金额却无数量")
            key = next((k for k in ids.split() if get(k)), "")
            if ids and not key:
                raise ValueError("缺业务流水号，无法查重")
            identity = get(key) if key else current + "|" + str(i) + "|" + name
            if kind == "抖音退款" and get("核销ID") and get("退款ID"):
                identity = get("核销ID") + ":" + get("退款ID")
            tag = (
                classify(ticket_kind or name, kind) if kind == "现场出票" else classify(name, kind)
            )
            if kind == "闸机":
                tag = tag or "未分票型"
            risk = kind == "现场出票" and re.search(
                "美团|同程|携程|抖音|永联|天天鲜|文商旅|团队|接待|换票", name
            )
            note = (
                "可能已含线上、团队或接待"
                if risk
                else "部分退款只冲金额"
                if get("退款类型") == "部分退款"
                else ""
            )
            result["rows"].append(
                dict(
                    meta,
                    line=i,
                    day=current,
                    channel=channel,
                    field=field or "人数",
                    name=name,
                    group=tag,
                    rawKind=ticket_kind if kind == "现场出票" else "",
                    gateChannel=gate_group(name) if kind == "闸机" else "",
                    dateField=dt or "表头日期",
                    qty=-q if back else q,
                    amount=-abs(amount) if back else amount,
                    refund=back,
                    key=digest("|".join([channel, "退" if back else "销", identity])),
                    note=note,
                    amounts={
                        k: get(k)[:30]
                        for k in choices
                        if k != field and re.fullmatch(r"[-+¥￥\d., ]+", get(k))
                    },
                )
            )
        except ValueError as e:
            result["errors"].append(dict(day=current, line=i, msg=str(e)))
    return result


def read_reference(raw, day):
    """读取获准的综管参考表，只返回目标日的总销售额，不将其他列持久化。"""
    if len(raw) > 8 * 1024**2:
        raise ValueError("参考表限 8 MB")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > 48 * 1024**2 or len(z.infolist()) > 500:
                raise ValueError()
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        values = []
        try:
            for ws in wb.worksheets:
                if ws.sheet_state != "visible":
                    continue
                ws.reset_dimensions()
                it = ws.iter_rows(values_only=True)
                for i, row in enumerate(it, 1):
                    if i > 15:
                        break
                    h = [re.sub(r"\s+", "", clean(v)) for v in row]
                    key = next(
                        (k for k in ("总销售额（元）", "总销售额(元)", "总销售额") if k in h), None
                    )
                    if h.count("日期") != 1 or not key or h.count(key) != 1:
                        continue
                    for j, cells in enumerate(it, i + 1):
                        if j > 10000:
                            raise ValueError()
                        r = dict(zip(h, cells))
                        if not clean(r.get("日期")):
                            continue
                        try:
                            match = dayof(r["日期"]) == day
                        except ValueError:
                            continue
                        if match:
                            values.append((ws.title, j, number(r.get(key), True)))
                    break
        finally:
            wb.close()
    except Exception:
        raise ValueError("参考表无法解析，检查文件、总销售额和公式缓存") from None
    if len(values) != 1:
        raise ValueError("未找到唯一对应日，请检查日期和总销售额（元）列")
    return values[0]
