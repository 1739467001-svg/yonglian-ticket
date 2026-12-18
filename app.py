import hmac
import io
import json
import os
import secrets
import sqlite3
import time
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, abort, g, jsonify, request, send_file, session
from werkzeug.exceptions import HTTPException

from imports import CATALOG, ONLINE, digest, number, parse, ticket_facts
from reports import (
    FIELDS,
    blank,
    brief,
    calc,
    example,
    export,
    mapped,
    validate,
    workbook,
)
from workflow import (
    OWNERS,
    ROLES,
    STAGES,
    TASKS,
    archive_summary,
    breakdown,
    checkpoint,
    gate_record,
    verify,
    visible,
)

app = Flask(__name__, static_folder="web", static_url_path="/assets")
ROOT = Path(os.getenv("DATA_DIR", "data"))
ROOT.mkdir(parents=True, exist_ok=True)
DEMO = os.getenv("DEMO", "0") == "1"
KEY = os.getenv("SECRET_KEY", "")
if not DEMO and (len(KEY) < 32 or any(len(os.getenv("PASS_" + k.upper(), "")) < 12 for k in ROLES)):
    raise RuntimeError("请运行 setup.sh 生成独立口令，或仅在本机设置 DEMO=1 启动演示")
app.config.update(
    SECRET_KEY=KEY or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
    MAX_CONTENT_LENGTH=32 * 1024**2,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=10),
)
CN = timezone(timedelta(hours=8))


def now():
    return datetime.now(CN)


def today():
    return now().date().isoformat()


def db():
    if "db" not in g:
        g.db = sqlite3.connect(ROOT / "reports.db", timeout=10)
        g.db.executescript(
            """CREATE TABLE IF NOT EXISTS reports(day TEXT PRIMARY KEY,body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts(ip TEXT,ts INTEGER);
        CREATE TABLE IF NOT EXISTS revisions(day TEXT,ver INTEGER,body TEXT,PRIMARY KEY(day,ver));"""
        )
    return g.db


@app.teardown_appcontext
def close(exc):
    if "db" in g:
        g.db.close()


def read(day):
    r = db().execute("SELECT body FROM reports WHERE day=?", (day,)).fetchone()
    d = json.loads(r[0]) if r else blank(day)
    if "gateInput" not in d["ticket"]:
        count, origin = gate_record(d)
        d["ticket"].update(
            gateInput=str(count) if origin == "模拟闸机" else "",
            gateSource="演示闸机凭证" if origin == "模拟闸机" else "",
        )
    return d


def write(d):
    db().execute(
        "INSERT OR REPLACE INTO reports VALUES (?,?)", (d["day"], json.dumps(d, ensure_ascii=False))
    )


def history(start, end):
    return [
        json.loads(r[0])
        for r in db().execute(
            "SELECT body FROM reports WHERE day BETWEEN ? AND ? ORDER BY day", (start, end)
        )
    ]


def seed():
    con = db()
    con.execute("BEGIN IMMEDIATE")
    if not con.execute("SELECT 1 FROM reports LIMIT 1").fetchone():
        for i in range(7):
            write(example((now().date() - timedelta(days=i)).isoformat(), i))
    con.commit()


if DEMO or os.getenv("SEED_SAMPLE") == "1":
    with app.app_context():
        seed()


def checkday(d):
    try:
        if date.fromisoformat(d).isoformat() != d:
            raise ValueError()
        return d
    except (ValueError, TypeError):
        abort(400, "请选择有效营业日")


def period():
    a, b = map(checkday, (request.values.get("from"), request.values.get("to")))
    if not 0 <= (date.fromisoformat(b) - date.fromisoformat(a)).days <= 61:
        abort(400, "查询须在 1 至 62 天内")
    return a, b


def role():
    value = session.get("role")
    return value if value in ROLES and session.get("schema") == 2 else None


def require(*roles):
    if role() not in roles:
        abort(403, "当前角色无操作权限")


def lock(day, ver):
    con = db()
    con.execute("BEGIN IMMEDIATE")
    d = read(day)
    if d["ver"] != int(ver):
        abort(409, "其他岗位已更新日报，请刷新后再核对")
    return d


def save(d, action, note=""):
    old = read(d["day"])
    if old["ver"]:
        db().execute(
            "INSERT INTO revisions VALUES (?,?,?)",
            (d["day"], old["ver"], json.dumps(old, ensure_ascii=False)),
        )
    d["ver"] += 1
    d["logs"].insert(
        0, dict(time=now().strftime("%Y-%m-%d %H:%M:%S"), role=role(), action=action, note=note)
    )
    write(d)
    db().commit()
    return view(d)


def view(d):
    if not visible(role(), d["stage"]):
        return dict(day=d["day"], hidden=True)
    c = calc(d)
    c["check"] = checkpoint(d)
    c["classes"] = breakdown(d, c)
    if role() == "leader":
        return dict(
            day=d["day"],
            stage=d["stage"],
            ticketNote=d["ticket"]["note"],
            ver=d["ver"],
            sample=d["sample"] or d.get("training", False),
            ops=d["ops"],
            admin=d["admin"],
            calc=c,
            table=mapped(d),
        )
    return dict(d, calc=c, table=mapped(d), brief=brief(d))


@app.before_request
def check():
    if DEMO and request.remote_addr not in ("127.0.0.1", "::1"):
        abort(403, "免口令演示限本机访问")
    if request.method == "POST" and request.headers.get("X-Report") != "1":
        abort(400, "请从工作台提交")
    if (
        request.path.startswith("/api/")
        and request.path not in ("/api/session", "/api/login")
        and not role()
    ):
        abort(401, "请先登录")


@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(HTTPException)
def handle(e):
    return jsonify(error="文件总大小请控制在 32 MB 内" if e.code == 413 else e.description), e.code


@app.errorhandler(ValueError)
def invalid(e):
    return jsonify(error=str(e)[:130] or "输入无效"), 400


@app.errorhandler(TypeError)
@app.errorhandler(KeyError)
@app.errorhandler(AttributeError)
def schema(e):
    return jsonify(error="数据不完整，请检查填写格式"), 400


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/session")
def info():
    return dict(
        role=role(),
        demo=DEMO,
        today=today(),
        roles=ROLES,
        stages=STAGES,
        owners=OWNERS,
        actions=TASKS,
        fields=FIELDS,
        ticketTypes=CATALOG["ticketTypes"],
        ai=bool(os.getenv("AI_URL") and os.getenv("AI_KEY") and os.getenv("AI_MODEL")),
    )


@app.post("/api/login")
def login():
    r = request.json["role"]
    if r not in ROLES:
        abort(400, "角色不存在")
    if not DEMO:
        ip = request.remote_addr
        con = db()
        con.execute("DELETE FROM attempts WHERE ts<?", (int(time.time()) - 300,))
        if con.execute("SELECT count(*) FROM attempts WHERE ip=?", (ip,)).fetchone()[0] >= 12:
            abort(429, "尝试过多，请稍后重试")
        if not hmac.compare_digest(
            request.json.get("password", "").encode(), os.environ["PASS_" + r.upper()].encode()
        ):
            con.execute("INSERT INTO attempts VALUES (?,?)", (ip, int(time.time())))
            con.commit()
            abort(401, "口令有误")
        con.commit()
    session.clear()
    session.permanent = True
    session["role"] = r
    session["schema"] = 2
    return info()


@app.post("/api/logout")
def logout():
    session.clear()
    return info()


@app.get("/api/day/<day>")
def report(day):
    return view(read(checkday(day)))


@app.get("/api/period")
def listing():
    require(*ROLES)
    a, b = period()
    result = []
    records = history(a, b)
    for d in records:
        if not visible(role(), d["stage"]):
            continue
        result.append(
            dict(
                calc(d),
                day=d["day"],
                stage=d["stage"],
                sample=d["sample"] or d.get("training", False),
                gate=d["ops"]["gate"],
                gateCount=gate_record(d)[0],
                weather=d["ops"]["weather"],
            )
        )
    return dict(days=result, summary=archive_summary(records, calc))


def cut(s, n=500):
    if not isinstance(s, str) or len(s) > n:
        abort(400, "文字过长或格式不符")
    return s.strip()


@app.post("/api/action")
def action():
    p = request.json
    act = p["act"]
    d = lock(checkday(p["day"]), p["ver"])
    stage = d["stage"]
    owner = OWNERS[stage]
    if act == "reset" and stage == 0 and d["sample"]:
        require("ticket")
        new = blank(d["day"])
        new.update(ver=d["ver"], logs=d["logs"])
        return save(new, "清空本日模拟数据")
    if stage == 3:
        abort(409, "已归档，禁止修改")
    require(owner)
    if act == "remove" and stage == 0:
        if not any(f["fp"] == p["fp"] for f in d["files"]):
            abort(400, "来源批次不存在")
        d["rows"] = [r for r in d["rows"] if r["fp"] != p["fp"]]
        d["files"] = [r for r in d["files"] if r["fp"] != p["fp"]]
        d["ticket"]["onlineChecked"] = False
        return save(d, "撤销导入", p["fp"][:12])
    if act not in ("save", "send", "back") or (act == "back" and not stage):
        abort(400, "操作不适用")
    if stage == 0:
        d["ticket"] = validate(p["ticket"])
        if any(r["channel"] == "闸机" for r in d["rows"]):
            d["ticket"].update(gateInput="", gateSource="")
        if calc(d)["imported"]:
            d["ticket"].update(offline="", offlineQty="")
    elif stage == 1:
        o = {k: cut(p["ops"].get(k, ""), 1200 if k == "summary" else 180) for k in d["ops"]}
        for k in ("visitor", "group", "gate"):
            if o[k]:
                o[k] = str(number(o[k]))
        d["ops"] = o
    else:
        a = {k: cut(p["admin"].get(k, "")) for k in d["admin"]}
        if a["reference"]:
            number(a["reference"], True)
        d["admin"] = a
    if act == "back":
        reason = cut(p.get("reason", ""))
        if not reason:
            abort(400, "请填写退回原因")
        d.update(stage=stage - 1, returned=reason)
        return save(d, "退回" + STAGES[stage - 1], reason)
    if act == "save":
        return save(d, "保存" + STAGES[stage])
    c = calc(d)
    if c["issues"]:
        abort(400, "、".join(c["issues"]))
    verify(d)
    if stage == 0:
        d["ops"]["summary"] = ""
        d["admin"]["memo"] = ""
        if c["gate"] is not None:
            d["ops"]["gate"] = str(c["gate"])
    if stage == 1:
        if not all(o[k] for k in ["weather", "group", "visitor", "gate"]):
            abort(400, "请补齐天气、散客人数、团队人数及入园人次")
        if int(o["group"]) + int(o["visitor"]) != int(o["gate"]) and not o["reason"]:
            abort(400, "散客和团队人数合计与入园人次不同，请填写分项差异说明")
        d["admin"]["memo"] = ""
        o["summary"] = o["summary"] or brief(d)
    if stage == 2:
        if not a["memo"]:
            abort(400, "请填写审核意见")
        if a["reference"] and not a["source"]:
            abort(400, "请注明参考金额来源")
    d.update(stage=stage + 1, returned="")
    return save(d, TASKS[stage])


@app.post("/api/import")
def upload():
    mode = request.form.get("mode", "preview")
    reconcile = mode == "period"
    if reconcile:
        require("ticket", "ops")
        start, end = period()
        d = blank(start)
    else:
        require("ticket")
        start = end = checkday(request.form.get("day"))
        d = read(start)
        if d["stage"] != 0 or d["sample"]:
            abort(400, "请选择空白营业日或先清空模拟数据")
    files = request.files.getlist("files")
    if not 1 <= len(files) <= 15:
        abort(400, "每次选择 1 至 15 份原表")
    opts = json.loads(request.form.get("opts", "{}"))
    seen = {r["key"]: r for r in d["rows"]}
    hashes = {f["fp"] for f in d["files"]}
    bundle = []
    fresh = []
    issues = []
    saved = []
    exclusions = []
    available = set()
    for file in files:
        raw = file.read()
        fp = digest(raw)
        if fp in hashes:
            bundle.append(dict(file=file.filename[:100], duplicate=True, fp=fp))
            continue
        hashes.add(fp)
        try:
            f = parse(raw, file.filename, opts.get("field", {}).get(fp, ""))
        except ValueError as e:
            issues.append(file.filename[:100] + " · " + str(e))
            continue
        rows = f.pop("rows")
        errors = f.pop("errors")
        days = sorted({r["day"] for r in rows + errors if r["day"]})
        available.update(days)
        f.update(dates=days, repeat=0, count=0, total=0, excluded=0, other=0)
        bundle.append(f)
        if reconcile and f["kind"] in ("闸机", "现场出票"):
            issues.append("月度核对仅接受线上原表")
            continue
        bad = [r for r in errors if not r["day"] or start <= r["day"] <= end]
        if bad:
            issues.append(
                f["file"]
                + " · "
                + str(len(bad))
                + " 行异常，"
                + "，".join(f"第{r['line']}行 {r['msg']}" for r in bad[:4])
            )
        if not rows and not errors:
            issues.append(f["file"] + " · 没有可读明细")
        for r in rows:
            if not start <= r["day"] <= end:
                f["other"] += 1
                continue
            ref = fp + "-" + str(r["line"])
            old = seen.get(r["key"])
            if old:
                if any(old[k] != r[k] for k in ("amount", "qty", "day", "name")):
                    issues.append(
                        f"{f['file']} 第{r['line']}行与 {old['file']} 第{old['line']}行流水相同但内容冲突"
                    )
                f["repeat"] += 1
                continue
            seen[r["key"]] = r
            if not reconcile:
                selected = opts.get("review", {}).get(ref, "")
                if selected == "skip":
                    exclusions.append(f"{r['file']} 第{r['line']}行")
                    f["excluded"] += 1
                    continue
                if selected:
                    if selected not in CATALOG["ticketTypes"] + ["其他"]:
                        abort(400, "请选择标准票型")
                    r["group"] = cut(selected, 30)
                    r["reviewed"] = True
                fresh.append(r)
            else:
                fresh.append(r)
            f["count"] += 1
            f["total"] += r["amount"]
        if f["count"]:
            saved.append(f)
    if len(fresh) > 15000 or len(fresh) + len(d["rows"]) > 20000:
        abort(400, "本次或当日明细过多，请分段处理")
    if reconcile:
        result = []
        ds = [v for v in history(start, end) if v["stage"] == 3]
        for name in ONLINE:
            month = [r for r in fresh if r["channel"] == name]
            actual = sum(r["amount"] for r in month)
            daily = sum(calc(v)["channels"].get(name, {}).get("amount", 0) for v in ds)
            if month or daily:
                result.append(
                    dict(
                        name=name,
                        actual=actual if month else None,
                        daily=daily,
                        diff=actual - daily if month else None,
                    )
                )
        return dict(
            files=bundle, errors=issues[:12], result=result, count=len(ds), dates=sorted(available)
        )
    pending = [r for r in fresh if (not r["group"] or r["note"]) and not r.get("reviewed")]
    if mode == "commit":
        d = lock(start, request.form.get("ver"))
        if d["stage"] != 0 or d["sample"]:
            abort(409, "状态已变化")
        if issues or pending:
            abort(400, "仍有异常行或未核票类")
        if opts.get("agree") is not True:
            abort(400, "请先确认计收规则")
        if exclusions and not cut(opts.get("reason", "")):
            abort(400, "请填写排除原因")
        if any(r["channel"] == "现场出票" for r in fresh) and d["ticket"]["offline"]:
            abort(400, "已有手填线下金额，请先清空并保存，避免覆盖")
        if any(r["channel"] == "闸机" for r in fresh) and d["ticket"].get("gateInput"):
            abort(400, "已有闸机补录，请先清空手填人数并保存，再导入闸机原表")
        for name in ["现场出票", "闸机"]:
            if len({r["fp"] for r in fresh + d["rows"] if r["channel"] == name}) > 1:
                abort(400, "每日仅接受一张" + name + "汇总表，先撤销旧表")
        if any(r["sheet"].startswith("示例数据") for r in fresh):
            d["training"] = True
        if any(r["channel"] in ONLINE for r in fresh):
            d["ticket"]["onlineChecked"] = False
        for r in fresh:
            if r["channel"] != "闸机":
                r.update(ticket_facts(r))
        d["rows"].extend(fresh)
        d["files"].extend(saved)
        note = "、".join(f["file"] for f in bundle)
        note += (
            " · 跳过重复文件 "
            + str(sum(bool(f.get("duplicate")) for f in bundle))
            + " 份，重复明细 "
            + str(sum(f.get("repeat", 0) for f in bundle))
            + " 行"
        )
        if exclusions:
            note += " · 排除 " + ",".join(exclusions) + "，" + cut(opts["reason"])
        return save(d, f"确认导入 {len(fresh)} 行", note)
    return dict(
        files=bundle, errors=issues[:12], rows=fresh, dates=sorted(available), pending=len(pending)
    )


@app.get("/api/export")
def download():
    require(*ROLES)
    a, b = period()
    ds = [
        d
        for d in history(a, b)
        if d["stage"] == 3 or (a == b and role() != "leader" and request.args.get("draft") == "1")
    ]
    if not ds:
        abort(404, "尚无可导出记录")
    if request.args.get("period") == "1" or a != b:
        failed = archive_summary(ds, calc)["invalid"]
        if failed:
            abort(409, "以下日期闸机数据未核平，无法导出月报 " + "、".join(failed))
    return send_file(
        io.BytesIO(export(ds, role() != "leader")),
        as_attachment=True,
        download_name=(
            "农耕园经营日报" if a == b and request.args.get("period") != "1" else "农耕园经营月报"
        )
        + f"_{a}_{b}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.get("/api/samples")
def samples():
    require("ticket")
    day = checkday(request.args.get("day"))
    books = {
        "抖音": [
            ["核销时间", "核销ID", "订单商品", "订单实收金额", "商家应得"],
            [day, "dy1", "成人票", 64, 60],
            [day, "dy2", "成人票", 64, 60],
        ],
        "美团": [
            ["美团订单号", "时间", "产品名称", "张数", "总销售", "应付金额"],
            ["mt1", day, "成人票", 1, 60, 55],
        ],
        "现场出票": [
            ["销售日期:" + day],
            ["散/团队", "票型", "数量", "金额"],
            ["散客", "成人票", 1, 60],
            ["团队", "研学", 4, 200],
        ],
        "闸机": [
            ["查询日期:" + day],
            ["景点名称", "票型", "人数"],
            ["农耕园", "散客", 4],
            ["", "团队", 4],
            ["", "小计", 8],
        ],
    }
    if request.args.get("one") in books:
        k = request.args["one"]
        return send_file(
            io.BytesIO(workbook([("示例数据" + k, books[k])])),
            download_name=k + "示例.xlsx",
            as_attachment=True,
        )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, rows in books.items():
            z.writestr(k + ".xlsx", workbook([("示例数据" + k, rows)]))
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="模拟原表_" + day + ".zip")


@app.post("/api/assist")
def assist():
    require("ops")
    p = request.json
    d = read(checkday(p["day"]))
    if d["stage"] != 1 or d["ver"] != p["ver"]:
        abort(409, "日报已更新")
    if not info()["ai"] or not os.environ["AI_URL"].startswith("https://"):
        abort(400, "模型未配置，使用本地模板")
    c = calc(d)
    facts = {
        k: round(c[v] / 100, 2)
        for k, v in zip(
            ["销售额", "散客", "线上", "线下", "团队", "二销", "退款"],
            ["total", "scatter", "online", "offline", "team", "extra", "refund"],
        )
    }
    payload = dict(
        model=os.environ["AI_MODEL"],
        temperature=0.1,
        max_tokens=300,
        messages=[
            dict(
                role="system",
                content="撰写简短中文景区经营摘要，金额单位元。线上和线下属于散客，退款已扣。只复述给定事实，不要推测，不给建议。",
            ),
            dict(role="user", content=json.dumps(facts, ensure_ascii=False)),
        ],
    )
    req = urllib.request.Request(
        os.environ["AI_URL"],
        json.dumps(payload).encode(),
        {"Authorization": "Bearer " + os.environ["AI_KEY"], "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            answer = json.loads(resp.read(65536))["choices"][0]["message"]["content"]
        return dict(summary=cut(answer, 1200))
    except Exception:
        abort(502, "模型暂不可用，可使用本地模板")


@app.post("/api/reference")
def reference():
    from imports import read_reference

    require("leader")
    d = read(checkday(request.form["day"]))
    if d["stage"] != 2:
        abort(409, "仅在终审时核对参考资料")
    f = request.files["file"]
    if not f.filename.lower().endswith(".xlsx"):
        abort(400, "请上传 xlsx 参考表")
    sheet, line, amount = read_reference(f.read(), d["day"])
    return dict(
        source=f"{f.filename[:100]} / {sheet} / 第{line}行",
        amount=amount,
        diff=amount - calc(d)["total"],
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "8317")), debug=False)
