"""🔒 校園助手後台：看所有用戶的團體目標、課表、考試 / 作業提醒（只讀，不會改到任何資料）。

- 只給管理者在自己電腦上看：用 start_admin.bat 啟動（只聽 127.0.0.1:8502），
  外網通道（start_public.bat）只接到 8501 的 App，外面的人連不到這裡。
- 就算有人把這個 port 轉出去，不是從本機連進來的請求也會直接被擋下（見 _local_only）。
- 團體資料依「團體」分開看；課表、考試 / 作業依「個人」分開看。
"""
from __future__ import annotations

import json
from datetime import datetime

import pandas as pd
import streamlit as st

from config import DATA_DIR, now_tw
from core.i18n import weekday
from core.storage import USERS_DIR
from core.ui import esc, html, inject_css

GROUPS_FILE = DATA_DIR / "groups.json"
USERS_FILE = DATA_DIR / "users.json"
LOCAL = {"127.0.0.1", "::1", "localhost"}
KIND = {"exam": "考試", "homework": "作業"}
LOG_TEXT = {  # 和 features/groups.py 的 _LOG_TEXT 一樣（中文）
    "create": "{who} 建立了團體", "join": "{who} 加入了團體", "add": "{who} 新增「{task}」給 {to}",
    "done": "{who} 完成了「{task}」", "undo": "{who} 把「{task}」改回未完成", "claim": "{who} 認領了「{task}」",
    "delete": "{who} 刪除了「{task}」", "edit_task": "{who} 修改了「{task}」", "nudge": "{who} 提醒 {to} 完成「{task}」",
    "edit": "{who} 修改了團體目標", "remove": "{who} 將 {to} 移出團體", "leave": "{who} 離開了團體",
}
CSS = """
.adm-meta{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:.9rem;opacity:.85;margin:-4px 0 10px}
.adm-log{margin:0;padding-left:1.2em;font-size:.88rem;line-height:1.7}
.adm-log span{opacity:.6;font-size:.8rem;margin-left:6px}
"""


# ---------- 讀資料（只讀） ----------
def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def load_users() -> dict[str, dict]:
    """{uid: {username, created}}（不讀密碼雜湊等欄位）。"""
    users = _read(USERS_FILE, {}).get("users", {})
    return {uid: {"username": u.get("username", "?"), "created": u.get("created", "")} for uid, u in users.items()}


def load_groups() -> list[dict]:
    groups = _read(GROUPS_FILE, {}).get("groups", {})
    return sorted(groups.values(), key=lambda g: g.get("created", ""), reverse=True)


def user_file(uid: str, name: str, default):
    return _read(USERS_DIR / uid / name, default)


def _dt(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def _when(text: str, with_time: bool = True) -> str:
    d = _dt(text)
    if not d:
        return ""
    return f"{d:%Y/%m/%d} {weekday(d.weekday())}" + (f" {d:%H:%M}" if with_time else "")


def _left(d: datetime, now: datetime, by_day: bool = False) -> str:
    """距離現在多久；by_day：只看日期（團體期限、小目標期限只有日期，當天都還算來得及）。"""
    days = (d.date() - now.date()).days
    if days < 0 or (not by_day and d < now):
        return "已過"
    return "今天" if days == 0 else "明天" if days == 1 else f"{days} 天後"


# ---------- 存取限制 ----------
def _local_only() -> None:
    ip = getattr(st.context, "ip_address", None)
    host = (st.context.headers.get("host") or "").split(":")[0].strip("[]")
    # 經過 Cloudflare 等代理時會有這些標頭：一律視為外部連線
    proxied = any(st.context.headers.get(h) for h in ("cf-connecting-ip", "x-forwarded-for", "x-real-ip"))
    if proxied or (ip and ip not in LOCAL) or host not in LOCAL:
        st.error("後台只能在本機開啟（http://localhost:8502）。")
        st.stop()


# ---------- 團體 ----------
def _group_view(g: dict, names: dict[str, str], now: datetime) -> None:
    name = lambda uid: names.get(uid, "（已刪除的帳號）")  # noqa: E731
    tasks = g.get("tasks", [])
    done = sum(t.get("done") for t in tasks)
    dl = _dt(g.get("deadline") or "")
    meta = [f"組長：<b>{esc(name(g.get('owner')))}</b>", f"成員 {len(g.get('members', []))} 人",
            f"進度 {done}/{len(tasks)}", f"建立於 {_when(g.get('created', ''), False)}",
            f"期限 {_when(g['deadline'], False)}（{_left(dl, now, by_day=True)}）" if dl else "沒有期限",
            f"邀請碼 <code>{esc(g.get('code', ''))}</code>"]
    if g.get("goal"):
        st.markdown(f"**目標：** {g['goal']}")
    html(f'<div class="adm-meta">{"".join(f"<span>{m}</span>" for m in meta)}</div>')
    if tasks:
        st.progress(done / len(tasks))

    c1, c2 = st.columns([1, 2])
    with c1:
        st.markdown("**成員**")
        rows = []
        for uid in g.get("members", []):
            mine = [t for t in tasks if t.get("assignee") == uid]
            rows.append({"成員": name(uid), "身分": "組長" if uid == g.get("owner") else "成員",
                         "負責": len(mine), "完成": sum(t.get("done") for t in mine)})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with c2:
        st.markdown("**小目標**")
        if tasks:
            rows = []
            for t in sorted(tasks, key=lambda t: (t.get("done", False), t.get("due") or "9999")):
                due = _dt(t.get("due") or "")
                state = "✅ 完成" if t.get("done") else ("⚠️ 過期" if due and due.date() < now.date() else "進行中")
                rows.append({"狀態": state, "小目標": t.get("title", ""),
                             "負責人": name(t["assignee"]) if t.get("assignee") else "（沒人負責）",
                             "期限": _when(t.get("due") or "", False), "備註": t.get("note", ""),
                             "建立者": name(t.get("created_by")), "完成時間": _when(t.get("done_at") or "")})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        else:
            st.caption("還沒有小目標")

    log = [e for e in reversed(g.get("log", [])) if e.get("kind") in LOG_TEXT]
    if log:
        with st.expander(f"最近動態（{len(log)} 筆）"):
            items = [LOG_TEXT[e["kind"]].format(who=f"<b>{esc(name(e.get('uid')))}</b>", task=esc(e.get("text", "")),
                                                 to=esc(name(e["to"]) if e.get("to") else "沒人"))
                     + f"<span>{_when(e.get('at', ''))}</span>" for e in log]
            html('<ul class="adm-log">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>")


def groups_tab(groups: list[dict], names: dict[str, str], now: datetime) -> None:
    if not groups:
        st.info("目前沒有任何團體。")
        return
    q = st.text_input("搜尋團體", placeholder="團體名稱、目標或成員名稱", key="adm_gq").strip().lower()
    shown = [g for g in groups if not q or q in " ".join(
        [g.get("name", ""), g.get("goal", "")] + [names.get(u, "") for u in g.get("members", [])]).lower()]
    st.caption(f"共 {len(shown)} 個團體" + (f"（搜尋「{q}」）" if q else ""))
    for g in shown:
        tasks = g.get("tasks", [])
        title = f"**{g.get('name', '（未命名）')}**　·　{len(g.get('members', []))} 人　·　小目標 {sum(t.get('done') for t in tasks)}/{len(tasks)}"
        with st.expander(title, expanded=len(shown) == 1):
            _group_view(g, names, now)


# ---------- 個人 ----------
def _summary(uid: str, now: datetime) -> dict:
    tt = user_file(uid, "timetable.json", {})
    exams = [e for e in user_file(uid, "exams.json", []) if isinstance(e, dict) and _dt(e.get("datetime", ""))]
    soon = [e for e in exams if _dt(e["datetime"]) >= now]
    return {"courses": len(tt.get("courses", [])) if isinstance(tt, dict) else 0,
            "exam": sum(e.get("kind", "exam") != "homework" for e in soon),
            "hw": sum(e.get("kind") == "homework" for e in soon), "past": len(exams) - len(soon)}


def _timetable(uid: str) -> None:
    from features.timetable import grid_html, load_data, slot_label  # 這兩個函式讀的是 session 裡那個 uid 的檔案
    st.session_state["auth_uid"] = uid
    data = load_data()
    if not data["courses"]:
        st.caption("沒有課表")
        return
    table, _ = grid_html(data)
    html(table)
    slots = {}
    for s in data["slots"]:
        slots.setdefault(s["course_id"], []).append(slot_label(s))
    rows = [{"課程": c.get("name", ""), "老師": c.get("teacher", ""), "教室": c.get("room", ""),
             "學分": c.get("credits", ""), "時段": "；".join(slots.get(c["id"], [])), "備註": c.get("note", "")}
            for c in data["courses"]]
    with st.expander(f"課程清單（{len(rows)} 門）"):
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _exams(uid: str, now: datetime) -> None:
    tt = user_file(uid, "timetable.json", {})
    courses = {c["id"]: c.get("name", "") for c in (tt.get("courses", []) if isinstance(tt, dict) else [])}
    exams = [e for e in user_file(uid, "exams.json", []) if isinstance(e, dict) and _dt(e.get("datetime", ""))]
    if not exams:
        st.caption("沒有考試或作業")
        return
    show_past = st.toggle("也顯示已過的", key=f"adm_past_{uid}")
    rows = []
    for e in sorted(exams, key=lambda e: _dt(e["datetime"])):
        d = _dt(e["datetime"])
        if d < now and not show_past:
            continue
        rows.append({"類型": KIND.get(e.get("kind"), "考試"), "科目 / 名稱": e.get("subject", ""),
                     "時間": _when(e["datetime"]), "剩下": _left(d, now), "地點": e.get("place", ""),
                     "連結課程": courses.get(e.get("course_id"), ""), "連結": " ".join(e.get("links", []) or [])})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                     column_config={"連結": st.column_config.LinkColumn("連結")})
    else:
        st.caption("沒有即將到來的考試或作業")


def people_tab(users: dict[str, dict], groups: list[dict], now: datetime) -> None:
    if not users:
        st.info("目前沒有任何用戶。")
        return
    sums = {uid: _summary(uid, now) for uid in users}
    in_groups = {uid: [g.get("name", "") for g in groups if uid in g.get("members", [])] for uid in users}
    rows = [{"用戶": u["username"], "註冊": _when(u["created"], False), "課程數": sums[uid]["courses"],
             "即將考試": sums[uid]["exam"], "即將作業": sums[uid]["hw"], "已過": sums[uid]["past"],
             "團體": "、".join(in_groups[uid])} for uid, u in users.items()]
    st.markdown("**所有用戶**")
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    order = sorted(users, key=lambda u: users[u]["username"].lower())
    busiest = max(order, key=lambda u: sums[u]["courses"] + sums[u]["exam"] + sums[u]["hw"] + sums[u]["past"])
    uid = st.selectbox("查看用戶", order, key="adm_user", index=order.index(busiest),  # 預設：資料最多的人
                       format_func=lambda u: f"{users[u]['username']}（課程 {sums[u]['courses']}、"
                                             f"考試 {sums[u]['exam']}、作業 {sums[u]['hw']}）")
    st.subheader(users[uid]["username"])
    html(f'<div class="adm-meta"><span>註冊於 {_when(users[uid]["created"], False)}</span>'
         f'<span>團體：{esc("、".join(in_groups[uid]) or "沒有")}</span><span>id <code>{uid}</code></span></div>')
    t1, t2 = st.tabs(["課表", "考試 / 作業提醒"])
    with t1:
        _timetable(uid)
    with t2:
        _exams(uid, now)


# ---------- 頁面 ----------
def main() -> None:
    st.set_page_config(page_title="校園助手後台", page_icon="🔒", layout="wide")
    _local_only()
    st.session_state["lang"] = "zh"
    inject_css(CSS)
    now = now_tw()
    users, groups = load_users(), load_groups()
    names = {uid: u["username"] for uid, u in users.items()}

    st.title("🔒 校園助手後台")
    st.caption(f"只讀，不會修改任何資料。資料時間 {now:%Y/%m/%d %H:%M}　·　重新整理頁面就會讀最新資料。")
    m = st.columns(4)
    m[0].metric("用戶", len(users))
    m[1].metric("團體", len(groups))
    m[2].metric("小目標（未完成 / 全部）",
                f"{sum(not t.get('done') for g in groups for t in g.get('tasks', []))} / {sum(len(g.get('tasks', [])) for g in groups)}")
    m[3].metric("有課表的用戶", sum(1 for uid in users if _summary(uid, now)["courses"]))

    tab_g, tab_p = st.tabs(["👥 團體目標（依團體）", "👤 課表與考試 / 作業（依個人）"])
    with tab_g:
        groups_tab(groups, names, now)
    with tab_p:
        people_tab(users, groups, now)


main()
