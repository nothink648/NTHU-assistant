"""📆 課表：依學校節次（或自訂時間）填入課程；同一門課第二次起可直接選用已填過的資料。

資料存在 data/timetable.json：
  courses：課程資料（名稱、教授、預設教室、學分、備註）
  slots  ：上課時段（哪一門課、星期幾、起訖時間）；一門課可以有很多個時段
節次時間定義在 config.py 的 PERIODS。
"""
from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import datetime, time

import streamlit as st

from config import PERIODS, now_tw
from core import nthu_api
from core.i18n import is_en, t, weekday
from core.storage import load_user_json, save_user_json
from core.icons import before_css, has, icon, label, tab_css
from core.ui import esc, hero, html
from features.base import Feature

DATA_FILE = "timetable.json"
NEW = "__new__"
ADD_AUTO, ADD_MANUAL = "auto", "manual"  # 新增方式：搜尋課程資料庫自動帶入 / 手動輸入
SRC_EXIST, SRC_NEW = "exist", "new"  # 手動輸入時：沿用已填過的課程 / 輸入新課程
MODE_P, MODE_C = "依學校節次", "自訂時間"  # 內部值（存在 session）；顯示文字用 mode_label()
PERIOD_TIME = {label: (start, end) for label, start, end in PERIODS}
PERIOD_LABELS = [p[0] for p in PERIODS]
PALETTE = ["#6C63FF", "#E5486F", "#2E9E6A", "#E08A1E", "#2C8BC9", "#9B51E0", "#B89A0B", "#1E9E94"]


def _safe_period(value, fallback: str = PERIOD_LABELS[0]) -> str:
    """節次防呆：值不在 PERIOD_LABELS 裡（None、舊資料、數字型別、被 Streamlit 清掉後的殘值…）就回退成 fallback。"""
    v = str(value).strip() if value is not None else ""
    if v in PERIOD_LABELS:
        return v
    return fallback if fallback in PERIOD_LABELS else PERIOD_LABELS[0]


def _pidx(value) -> int:
    """安全版的 PERIOD_LABELS.index()：保證不會丟 ValueError。"""
    return PERIOD_LABELS.index(_safe_period(value))


def _parse_time(hhmm, fallback: time) -> time:
    try:
        h, m = map(int, str(hhmm).split(":"))
        return time(h, m)
    except (ValueError, TypeError):
        return fallback


def _tint(hex_color: str, alpha: float = 0.22) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


# ---------- 資料邏輯（可被其他頁面重複使用） ----------
def load_data() -> dict:
    data = load_user_json(DATA_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("courses", [])
    data.setdefault("slots", [])
    return data


def save_data(data: dict) -> None:
    save_user_json(DATA_FILE, data)


def to_min(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def overlaps(a_start: str, a_end: str, b_start: str, b_end: str) -> bool:
    return to_min(a_start) < to_min(b_end) and to_min(a_end) > to_min(b_start)


def find_course(data: dict, course_id: str) -> dict | None:
    return next((c for c in data["courses"] if c["id"] == course_id), None)


def course_colors(data: dict) -> dict[str, str]:
    """每門課的代表色（課表方塊、考試卡片共用同一個顏色）。"""
    return {c["id"]: PALETTE[i % len(PALETTE)] for i, c in enumerate(data["courses"])}


def exams_by_course(now: datetime | None = None) -> dict[str, list[dict]]:
    """{課程 id: [即將到來、有連結這門課的考試 / 作業]}（延遲 import，避免和考試頁互相 import）。"""
    from features.exam_reminder import get_upcoming_exams
    result: dict[str, list[dict]] = {}
    for e in get_upcoming_exams(now):
        if e.get("course_id"):
            result.setdefault(e["course_id"], []).append(e)
    return result


def mode_label(mode: str) -> str:
    return t(mode, "School periods") if mode == MODE_P else t(mode, "Custom time")


def slot_label(slot: dict) -> str:
    p = slot.get("periods")
    if p:
        period = (t(f"第{p[0]}節", f"Period {p[0]}") if p[0] == p[1]
                  else t(f"第{p[0]}–{p[1]}節", f"Periods {p[0]}–{p[1]}"))
    else:
        period = t("自訂", "Custom")
    return f"{weekday(slot['day'])}　{period}　{slot['start']}–{slot['end']}"


def today_classes(now: datetime | None = None) -> list[tuple[dict, dict]]:
    """今天的課：[(slot, course), ...]，依開始時間排序。"""
    now = now or now_tw()
    data = load_data()
    courses = {c["id"]: c for c in data["courses"]}
    items = [(s, courses[s["course_id"]]) for s in data["slots"]
             if s["day"] == now.weekday() and s["course_id"] in courses]
    return sorted(items, key=lambda x: to_min(x[0]["start"]))


# ---------- 新增表單的狀態與 callback ----------
def _init_state() -> None:
    ss = st.session_state
    ss.setdefault("tt_course", NEW)
    ss.setdefault("tt_src", SRC_NEW)
    for k in ("tt_name", "tt_teacher", "tt_room", "tt_note"):
        ss.setdefault(k, "")
    ss.setdefault("tt_credits", 2.0)
    ss.setdefault("tt_days", [])
    ss.setdefault("tt_mode", MODE_P)
    ss.setdefault("tt_p_start", PERIODS[0][0])
    ss.setdefault("tt_p_end", PERIODS[0][0])
    ss.setdefault("tt_c_start", time(8, 0))
    ss.setdefault("tt_c_end", time(9, 0))
    ss.setdefault("tt_msgs", [])
    ss.setdefault("tt_lookup_msgs", [])
    ss.setdefault("tt_ed_open", set())  # 「課程管理」中目前展開的時段編輯框（slot id 或 new_<課程 id>）
    _sanitize_periods("tt")


def _sanitize_periods(prefix: str) -> None:
    """每次重跑、建立節次選單之前先校正：起訖節次一定是 PERIOD_LABELS 裡的有效值。

    selectbox 的值存在 session_state；切到「自訂時間」或「自動帶入」時選單沒有被畫出來，
    Streamlit 會把它的 key 清掉，之後再補回或從舊資料帶入時就可能出現不在清單中的值，
    這正是 .index() 丟出 ValueError 的來源。這裡統一修正，所有 .index() 也改用 _pidx()。
    """
    ss = st.session_state
    start = _safe_period(ss.get(f"{prefix}_p_start"))
    ss[f"{prefix}_p_start"] = start
    ss[f"{prefix}_p_end"] = _safe_period(ss.get(f"{prefix}_p_end"), start)


def _on_course_change() -> None:
    """選了已填過的課程 → 自動帶入資料；選「新課程」→ 清空。"""
    ss = st.session_state
    course = find_course(load_data(), ss.tt_course)
    ss.tt_name = course["name"] if course else ""
    ss.tt_teacher = course.get("teacher", "") if course else ""
    ss.tt_room = course.get("room", "") if course else ""
    ss.tt_credits = float(course.get("credits", 0)) if course else 2.0
    ss.tt_note = course.get("note", "") if course else ""


def _on_src_change() -> None:
    """切換「已填過的課程 / 新課程」：已填過的先帶入第一門課，新課程則清空欄位。"""
    ss = st.session_state
    if ss.tt_src == SRC_NEW:
        ss.tt_course = NEW
    else:
        courses = sorted(load_data()["courses"], key=lambda c: c["name"].casefold())
        ss.tt_course = courses[0]["id"] if courses else NEW
    _on_course_change()


def _on_start_change(prefix: str = "tt") -> None:
    """開始節次改了 → 結束節次若早於開始就跟著調整（新增表單與時段編輯框共用）。"""
    ss = st.session_state
    start = _safe_period(ss.get(f"{prefix}_p_start"))
    end = _safe_period(ss.get(f"{prefix}_p_end"), start)
    ss[f"{prefix}_p_start"] = start
    ss[f"{prefix}_p_end"] = start if _pidx(end) < _pidx(start) else end


def _slot_time(prefix: str) -> tuple[tuple[str, str, list | None] | None, str | None]:
    """讀取表單（prefix_mode / _p_start / _p_end / _c_start / _c_end）→ ((start, end, periods), None) 或 (None, 錯誤訊息)。"""
    ss = st.session_state
    if ss.get(f"{prefix}_mode", MODE_P) == MODE_P:
        a = _safe_period(ss.get(f"{prefix}_p_start"))
        b = _safe_period(ss.get(f"{prefix}_p_end"), a)
        if _pidx(b) < _pidx(a):
            return None, t("結束節次不能早於開始節次", "The end period cannot be before the start period")
        return (PERIOD_TIME[a][0], PERIOD_TIME[b][1], [a, b]), None
    c_start, c_end = ss.get(f"{prefix}_c_start"), ss.get(f"{prefix}_c_end")
    if not isinstance(c_start, time) or not isinstance(c_end, time) or c_end <= c_start:
        return None, t("結束時間必須晚於開始時間", "The end time must be after the start time")
    return (f"{c_start:%H:%M}", f"{c_end:%H:%M}", None), None


def _overlap_notes(data: dict, course_id: str, day: int, start: str, end: str, skip_id: str | None = None) -> list[str]:
    """和其他課程時間重疊的提醒（skip_id：編輯時略過自己）。"""
    notes = []
    for s in data["slots"]:
        if s.get("id") == skip_id or s["day"] != day or not overlaps(start, end, s["start"], s["end"]):
            continue
        other = find_course(data, s["course_id"])
        if other and other["id"] != course_id:
            notes.append(t(f"{weekday(day)} 與「{other['name']}」時間重疊", f"{weekday(day)}: overlaps with “{other['name']}”"))
    return notes


def _add_slots() -> None:
    ss = st.session_state
    err = lambda text: ss.tt_msgs.append(("error", text))
    name = ss.tt_name.strip()
    if not name:
        return err(t("請輸入課程名稱", "Please enter a course name"))
    if not ss.tt_days:
        return err(t("請至少選一個星期", "Please choose at least one day"))

    when, problem = _slot_time("tt")
    if problem:
        return err(problem)
    start, end, periods = when

    data = load_data()
    picked = find_course(data, ss.tt_course)
    if picked and picked["name"].casefold() == name.casefold():
        course = picked  # 沿用已填過的課程（教授、學分、備註可順手更新）
    else:  # 新課程，或改了名字 → 以名字比對，沒有就建立（改名請到「課程管理」）
        course = next((c for c in data["courses"] if c["name"].casefold() == name.casefold()), None)
        if course is None:
            course = {"id": uuid.uuid4().hex}
            data["courses"].append(course)
    course.update(name=name, teacher=ss.tt_teacher.strip(), room=ss.tt_room.strip(),
                  credits=float(ss.tt_credits), note=ss.tt_note.strip())

    added, notes = [], []
    for d in sorted(ss.tt_days):
        if any(s["course_id"] == course["id"] and s["day"] == d and s["start"] == start
               and s["end"] == end for s in data["slots"]):
            notes.append(t(f"{weekday(d)}已有相同時段，略過", f"{weekday(d)}: same slot already exists, skipped"))
            continue
        for s in data["slots"]:
            if s["day"] == d and overlaps(start, end, s["start"], s["end"]):
                other = find_course(data, s["course_id"])
                if other and other["id"] != course["id"]:
                    notes.append(t(f"{weekday(d)} 與「{other['name']}」時間重疊", f"{weekday(d)}: overlaps with “{other['name']}”"))
        data["slots"].append({"id": uuid.uuid4().hex, "course_id": course["id"], "day": d,
                              "periods": periods, "start": start, "end": end,
                              "room": ss.tt_room.strip()})
        added.append(weekday(d))
    save_data(data)

    ss.tt_course = course["id"]  # 之後再填同一門課的其他時段更方便
    ss.tt_src = SRC_EXIST
    if added:
        ss.tt_days = []  # 清空星期，避免重複按到又加一次
        ss.tt_msgs.append(("success", t(f"已新增「{name}」：{'、'.join(added)} {start}–{end}",
                                         f"Added “{name}”: {', '.join(added)} {start}–{end}")))
    for n in notes:
        ss.tt_msgs.append(("warning", n))


# ---------- 從課程資料庫帶入（NTHU Data API /courses） ----------
DAY_CODES = "MTWRFSU"  # 校務系統的星期代號：M=週一 … U=週日
SEARCH_LIMIT = 40


def semester_label(code: str) -> str:
    """'11510' → '115 上' / '115 Fall'。"""
    year, term = code[:3], code[3:4]
    return f"{year} " + {"1": t("上", "Fall"), "2": t("下", "Spring")}.get(term, t("暑", "Summer"))


def load_semesters() -> list[str]:
    data, _ = nthu_api.get("/courses/semesters", ttl=86400)
    return [s for s in data or [] if isinstance(s, str)]


def load_catalog(semester: str) -> tuple[list[dict], str | None]:
    data, err = nthu_api.get(f"/courses/{semester}", ttl=86400)  # 一學期約 3000 門、4 MB，一天抓一次就好
    return [c for c in data or [] if isinstance(c, dict) and c.get("id")], err


def course_code(c: dict) -> str:
    """'11510CS  233601' → 'CS 233601'（去掉學期與多餘空白）。"""
    return re.sub(r"\s+", " ", str(c.get("id", ""))[5:]).strip()


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or ""))).casefold()


def search_catalog(catalog: list[dict], query: str) -> list[dict]:
    """課號（可省略空白與學期）、中英文課名、老師名字都能搜；多個關鍵字要全部符合。"""
    words = [_norm(w) for w in query.split() if w.strip()]
    if not words:
        return []
    out = []
    for c in catalog:
        hay = _norm(" ".join([c["id"], c.get("chinese_title") or "", c.get("english_title") or ""]
                             + [f"{p.get('name_zh') or ''}{p.get('name_en') or ''}" for p in c.get("lecturers") or []]))
        if all(w in hay for w in words):
            out.append(c)
    # 課號完全符合的排最前面，其次是未停開的
    q = _norm(query)
    out.sort(key=lambda c: (not _norm(c["id"]).endswith(q), bool(c.get("is_cancelled"))))
    return out[:SEARCH_LIMIT]


def catalog_name(c: dict) -> str:
    # NFKC：全形英數字（微積分Ｂ一）轉成半形，和手動輸入的課名一致
    zh, en = (unicodedata.normalize("NFKC", c.get(k) or "").strip() for k in ("chinese_title", "english_title"))
    return t(zh or en, en or zh)


def catalog_teacher(c: dict) -> str:
    names = [t(p.get("name_zh") or p.get("name_en") or "", p.get("name_en") or p.get("name_zh") or "")
             for p in c.get("lecturers") or []]
    return t("、", ", ").join(n for n in names if n)


def catalog_room(classroom: str) -> str:
    """'GEN II綜二203' → '綜二203'（中文介面去掉英文館名代號）；多餘空白一律拿掉。"""
    room = re.sub(r"\s+", " ", classroom or "").strip()
    if not is_en():
        room = re.sub(r"^[A-Za-z][A-Za-z0-9 .&-]*?(?=[一-鿿])", "", room)
        room = re.sub(r"(?<=[一-鿿])\s+(?=\w)", "", room)
    return room


def catalog_slots(c: dict) -> list[dict]:
    """meetings 的 time_codes（例如 W2、W3、W4）→ 每天連續的節次合併成一個時段。"""
    slots = []
    for m in c.get("meetings") or []:
        by_day: dict[int, list[int]] = {}
        for code in m.get("time_codes") or []:
            if len(code) == 2 and code[0] in DAY_CODES and code[1] in PERIOD_LABELS:
                by_day.setdefault(DAY_CODES.index(code[0]), []).append(PERIOD_LABELS.index(code[1]))
        for day, idx in sorted(by_day.items()):
            idx = sorted(set(idx))
            run = [idx[0]]
            for i in idx[1:] + [None]:
                if i is not None and i == run[-1] + 1:
                    run.append(i)
                    continue
                a, b = PERIOD_LABELS[run[0]], PERIOD_LABELS[run[-1]]
                slots.append({"day": day, "periods": [a, b], "start": PERIOD_TIME[a][0], "end": PERIOD_TIME[b][1],
                              "room": catalog_room(m.get("classroom", ""))})
                if i is not None:
                    run = [i]
    return slots


def catalog_option(c: dict) -> str:
    times = " ".join(f"{weekday(s['day'])}{s['periods'][0]}" + (f"-{s['periods'][1]}" if s["periods"][1] != s["periods"][0] else "")
                     for s in catalog_slots(c)) or t("無固定時間", "no fixed time")
    cr = float(c.get("credits") or 0)
    parts = [course_code(c), catalog_name(c), catalog_teacher(c), t(f"{cr:g} 學分", f"{cr:g} cr"), times]
    if c.get("is_cancelled"):
        parts.append(t("已停開", "cancelled"))
    return "　·　".join(p for p in parts if p)


def _add_catalog_course(c: dict) -> None:
    """把整門課（課程資料 + 所有上課時段）加入課表。同名課程沿用、相同時段不重複加入。"""
    ss = st.session_state
    data = load_data()
    name = catalog_name(c)
    slots = catalog_slots(c)
    course = next((x for x in data["courses"] if x["name"].casefold() == name.casefold()), None)
    if course is None:
        course = {"id": uuid.uuid4().hex}
        data["courses"].append(course)
    course.update(name=name, teacher=catalog_teacher(c), room=slots[0]["room"] if slots else course.get("room", ""),
                  credits=float(c.get("credits") or 0), code=course_code(c),
                  note="Offered in English" if c.get("language_code") == "en" else course.get("note", ""))

    added, notes = [], []
    for s in slots:
        if any(x["course_id"] == course["id"] and x["day"] == s["day"] and x["start"] == s["start"]
               and x["end"] == s["end"] for x in data["slots"]):
            notes.append(t(f"{weekday(s['day'])} {s['start']} 已有相同時段，略過",
                           f"{weekday(s['day'])} {s['start']}: same slot already exists, skipped"))
            continue
        for x in data["slots"]:
            other = find_course(data, x["course_id"])
            if x["day"] == s["day"] and overlaps(s["start"], s["end"], x["start"], x["end"]) and other \
                    and other["id"] != course["id"]:
                notes.append(t(f"{weekday(s['day'])} 與「{other['name']}」時間重疊",
                               f"{weekday(s['day'])}: overlaps with “{other['name']}”"))
        data["slots"].append({"id": uuid.uuid4().hex, "course_id": course["id"], **s})
        added.append(f"{weekday(s['day'])} {s['start']}–{s['end']}")
    save_data(data)

    if added:
        ss.tt_lookup_msgs.append(("success", t(f"已加入「{name}」：{'、'.join(added)}", f"Added “{name}”: {', '.join(added)}")))
    elif not slots:
        ss.tt_lookup_msgs.append(("info", t(f"「{name}」沒有固定上課時間，只加入課程資料（可到「課程管理」查看）",
                                     f"“{name}” has no fixed class time; only the course info was added")))
    for n in notes:
        ss.tt_lookup_msgs.append(("warning", n))


def _catalog_lookup() -> None:
    semesters = load_semesters()
    with st.container(border=True, key="tt_lookup"):
        st.markdown(f"**{icon('search') or '🔍'} {t('輸入課號或課名，一鍵加入課表', 'Find a course by number or name')}**",
                    unsafe_allow_html=True)
        if not semesters:
            st.warning(t("暫時連不上課程資料 API，請改選上方的「手動輸入」。",
                         "The course API is unreachable right now; please switch to “Manual entry” above."))
            return
        c1, c2 = st.columns([1, 3])
        sem = c1.selectbox(t("學期", "Semester"), semesters, format_func=semester_label, key="tt_sem")
        q = c2.text_input(t("課號 / 課名 / 老師", "Course no. / name / teacher"), key="tt_q",
                          placeholder=t("例如：CS 233601、離散數學、微積分 顏東勇", "e.g. CS 233601, Discrete Mathematics"))
        # 範例教學：直接固定展示在輸入框下方（不收合）
        _search_tutorial()
        if not q.strip():
            _search_help()
            return
        with st.spinner(t("正在載入本學期課程…", "Loading this semester's courses…")):
            catalog, err = load_catalog(sem)
        if err:
            st.caption(err)
        found = search_catalog(catalog, q)
        if not found:
            st.info(t("找不到符合的課程，換個關鍵字試試；資料庫沒有的課請改選「手動輸入」。",
                      "No matching courses. Try another keyword, or switch to “Manual entry” for courses not in the catalog."))
            _search_help()
            return
        by_id = {c["id"]: c for c in found}
        pick = st.selectbox(t(f"搜尋結果（{len(found)} 筆{'，只列前 ' + str(SEARCH_LIMIT) + ' 筆' if len(found) >= SEARCH_LIMIT else ''}）",
                              f"Results ({len(found)})"), list(by_id), format_func=lambda i: catalog_option(by_id[i]),
                            key="tt_pick")
        c = by_id[pick]
        rooms = "、".join(dict.fromkeys(s["room"] for s in catalog_slots(c) if s["room"]))
        info = [t(f"教室：{rooms}", f"Room: {rooms}") if rooms else "",
                t("英文授課", "Taught in English") if c.get("language_code") == "en" else ""]
        if any(info):
            st.caption("　·　".join(i for i in info if i))
        st.button(label("add", t("加入課表", "Add to timetable")), type="primary", key="tt_lookup_add",
                  on_click=_add_catalog_course, args=(c,), disabled=bool(c.get("is_cancelled")))
    _show_msgs("tt_lookup_msgs")


def _search_help() -> None:
    """可以被搜尋到的輸入格式。"""
    lines = [
        t("可以這樣輸入：", "You can search by:"),
        t("・課號：CS 233601、cs233601（大小寫、空白都沒關係），只打開頭 CS 2336 也可以",
          "・Course no.: CS 233601 or cs233601 (case and spaces don't matter); a prefix like CS 2336 also works"),
        t("・課名：中文或英文，打一部分也可以，例如 離散數學、微積分、Calculus",
          "・Course name: Chinese or English, or just part of it, e.g. Calculus, Discrete, 微積分"),
        t("・老師：例如 顏東勇", "・Teacher: e.g. 顏東勇"),
        t("・多個關鍵字用空格隔開，要全部符合，例如 微積分 顏東勇",
          "・Several keywords separated by spaces must all match, e.g. Calculus 顏東勇"),
    ]
    st.caption("  \n".join(lines))


# 自動帶入教學：把官方課表的一格「還原 + 標號」，對應到搜尋框該打什麼。用 app 既有主題變數（currentColor 自動深淺）
_TUTORIAL_CSS = """<style>
.ttut{font-size:.9rem;line-height:1.55}
.ttut .cap{font-weight:700;margin:0 0 6px;color:var(--acc-text)}
.ttut .wrap{display:flex;gap:16px;align-items:flex-start;flex-wrap:wrap}
.ttut .col{flex:1 1 230px;min-width:0}
.ttut .blk{border:1px solid var(--line);border-radius:12px;overflow:hidden;background:var(--card-bg);max-width:290px}
.ttut .blk .day{background:var(--acc-soft);color:var(--acc-text);font-weight:800;text-align:center;padding:6px 8px;border-bottom:1px solid var(--line)}
.ttut .blk .rows{padding:11px 12px;display:flex;flex-direction:column;gap:8px}
.ttut .row{display:flex;align-items:center;gap:9px}
.ttut .row .tx{flex:1;min-width:0;text-align:center}
.ttut .row.dim{opacity:.5}
.ttut .sem{opacity:.42;font-weight:400}
.ttut .num{flex:none;width:21px;height:21px;border-radius:50%;background:var(--acc);color:#fff;font-size:.74rem;font-weight:800;display:grid;place-items:center}
.ttut .num.alt{background:transparent;color:var(--acc-text);border:1.5px solid var(--acc-line)}
.ttut ul{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:9px}
.ttut li{display:flex;gap:9px;align-items:flex-start}
.ttut li .num{margin-top:1px}
.ttut li .tx{flex:1;min-width:0}
.ttut code{background:var(--acc-soft);color:var(--acc-text);padding:1px 7px;border-radius:6px;font-weight:700;font-size:.86em;white-space:nowrap}
.ttut s{opacity:.5}
.ttut .tip{margin-top:12px;background:var(--acc-soft);border:1px solid var(--acc-line);border-radius:10px;padding:8px 11px;color:var(--acc-text);font-size:.85rem}
@media (max-width:560px){.ttut .blk{max-width:none}}
</style>"""


def _search_tutorial() -> None:
    """看著官方課表的一格，示範要在搜尋框填什麼才找得到課。"""
    block = (
        '<div class="blk"><div class="day">星期二　TUE</div><div class="rows">'
        '<div class="row"><span class="num">1</span><div class="tx"><span class="sem">11510</span><b>PHYS 113304</b></div></div>'
        '<div class="row"><span class="num">2</span><div class="tx">普通物理 B 一</div></div>'
        '<div class="row dim"><span class="num alt">·</span><div class="tx">DELTA 台達 107</div></div>'
        '<div class="row"><span class="num">3</span><div class="tx">General Physics B (I)</div></div>'
        '</div></div>')
    items = [
        ('1', t("課號 <code>PHYS 113304</code>——前面的 <s>11510</s> 是學期代碼，<b>不用打</b>；"
                "只打開頭 <code>PHYS 1133</code> 也找得到",
                "Course no. <code>PHYS 113304</code> — the <s>11510</s> prefix is the semester, "
                "<b>skip it</b>; a prefix like <code>PHYS 1133</code> works too")),
        ('2', t("中文課名 <code>普通物理</code>（打一部分就好）", "Chinese name <code>普通物理</code> (part of it is fine)")),
        ('3', t("英文課名 <code>General Physics</code>", "English name <code>General Physics</code>")),
        ('alt', t("也可以用<b>老師名字</b>搜",
                  "or search by the <b>teacher's name</b>")),
    ]
    lis = "".join(
        f'<li><span class="num {"alt" if k == "alt" else ""}">{"+" if k == "alt" else k}</span>'
        f'<div class="tx">{txt}</div></li>' for k, txt in items)
    body = (
        '<div class="ttut">' + _TUTORIAL_CSS + '<div class="wrap">'
        '<div class="col" style="flex:0 1 290px">'
        f'<div class="cap">{t("你的課表會長這樣 👇", "Your timetable shows a block like this 👇")}</div>{block}</div>'
        '<div class="col">'
        f'<div class="cap">{t("在搜尋框輸入其中一種，選到課按「加入課表」：", "Type any one of these, then pick the course and tap Add:")}</div>'
        f'<ul>{lis}</ul>'
        f'<div class="tip">{t("教室（DELTA 台達 107）不用自己打——選到課程後，教室、上課星期與節次都會一起自動帶入。", "You don\'t type the room (DELTA 台達 107): once you pick the course, its room, days and periods are all filled in automatically.")}</div>'
        '</div></div></div>')
    html(body)


def _show_msgs(key: str) -> None:
    """訊息顯示在按鈕正下方，按下去立刻看得到結果（顯示一次就清掉）。"""
    ss = st.session_state
    msgs, ss[key] = ss.get(key, []), []
    for kind, text in msgs:
        if kind == "success":
            st.toast(text, icon=":material/check_box:")
        getattr(st, kind)(text)


# ---------- 課表格子 ----------
def build_blocks(slots: list[dict]) -> list[dict]:
    """把同一門課、同一天、節次相連（或重疊）的時段合併成一個方塊。

    回傳 [{day, course_id, i0, i1, slots}]，i0 / i1 是 PERIODS 的列索引（含）。
    """
    per: dict[tuple, list] = {}
    for s in slots:
        hit = [i for i, (_, a, b) in enumerate(PERIODS) if overlaps(s["start"], s["end"], a, b)]
        if hit:
            per.setdefault((s["day"], s["course_id"]), []).append((hit[0], hit[-1], s))
    blocks = []
    for (day, cid), items in per.items():
        cur = None
        for i0, i1, s in sorted(items, key=lambda x: x[0]):
            if cur and i0 <= cur["i1"] + 1:  # 相連 → 接在同一個方塊
                cur["i1"] = max(cur["i1"], i1)
                cur["slots"].append(s)
            else:
                cur = {"day": day, "course_id": cid, "i0": i0, "i1": i1, "slots": [s]}
                blocks.append(cur)
    return blocks


def assign_lanes(day_blocks: list[dict]) -> None:
    """不同課程時間重疊（衝突）時，讓它們左右並排而不是疊在一起。"""
    groups: list[dict] = []
    for b in sorted(day_blocks, key=lambda b: (b["i0"], b["i1"])):
        if groups and b["i0"] <= groups[-1]["end"]:
            groups[-1]["blocks"].append(b)
            groups[-1]["end"] = max(groups[-1]["end"], b["i1"])
        else:
            groups.append({"blocks": [b], "end": b["i1"]})
    for g in groups:
        lane_end: list[int] = []
        for b in g["blocks"]:
            for k, e in enumerate(lane_end):
                if b["i0"] > e:
                    b["lane"], lane_end[k] = k, b["i1"]
                    break
            else:
                b["lane"] = len(lane_end)
                lane_end.append(b["i1"])
        for b in g["blocks"]:
            b["lanes"] = len(lane_end)


def grid_html(data: dict) -> tuple[str, list[dict]]:
    """回傳 (週課表 HTML, 對不到任何節次的時段)。用 CSS grid，相連的課會合成一個方塊。"""
    courses = {c["id"]: c for c in data["courses"]}
    accent = course_colors(data)
    exams = exams_by_course()
    slots =[s for s in data["slots"] if s["course_id"] in courses]
    days = list(range(5)) + [d for d in (5, 6) if any(s["day"] == d for s in slots)]
    col = {d: k + 2 for k, d in enumerate(days)}  # grid 欄號（第 1 欄是節次）

    orphans = [s for s in slots
               if not any(overlaps(s["start"], s["end"], a, b) for _, a, b in PERIODS)]
    blocks = [b for b in build_blocks(slots) if b["day"] in col]
    for d in days:
        assign_lanes([b for b in blocks if b["day"] == d])

    cells = ['<div class="tt-h" style="grid-row:1;grid-column:1"></div>']
    today = now_tw().weekday()
    cells += [f'<div class="tt-h{" today" if d == today else ""}" style="grid-row:1;grid-column:{col[d]}">'
              f'{weekday(d)}</div>' for d in days]
    for i, (period, a, b) in enumerate(PERIODS):
        cells.append(f'<div class="tt-p" style="grid-row:{i + 2};grid-column:1">{esc(period)}'
                     f'<small>{a}<br>{b}</small></div>')
        cells += [f'<div class="tt-e" style="grid-row:{i + 2};grid-column:{col[d]}"></div>' for d in days]

    for n, b in enumerate(sorted(blocks, key=lambda b: (b["day"], b["i0"]))):
        c = courses[b["course_id"]]
        color = accent[b["course_id"]]
        rooms = list(dict.fromkeys(s["room"] for s in b["slots"] if s.get("room")))
        lines = [f"<b>{esc(c['name'])}</b>"]
        if rooms:
            lines.append(f'<span class="tt-r">{icon("pin")}{esc(" / ".join(rooms))}</span>')
        if c.get("teacher"):
            lines.append(f'<span class="tt-t">{esc(c["teacher"])}</span>')  # 手機上隱藏（版面太窄）
        if exams.get(b["course_id"]):  # 連結到這門課的下一個考試 / 作業
            e = exams[b["course_id"]][0]
            kind = t("作業", "Homework") if e.get("kind") == "homework" else t("考試", "Exam")
            lines.append(f'<span class="tt-x">{icon("edit") or "📝"}<span class="tt-k"> {kind}</span> '
                         f'{e["datetime"][5:10].replace("-", "/")}</span>')
        w = 100 / b["lanes"]
        cells.append(
            f'<div class="tt-c" style="grid-row:{b["i0"] + 2} / span {b["i1"] - b["i0"] + 1};'
            f'grid-column:{col[b["day"]]};width:{w:.2f}%;margin-left:{b["lane"] * w:.2f}%;'
            f'background:{_tint(color)};border-left:4px solid {color};animation-delay:{min(n, 12) * 0.04:.2f}s"'
            f' title="{esc(c["name"])}　{esc(c.get("note", ""))}">{"".join(lines)}</div>')  # 每行 display:block

    # 欄寬寫在 core/ui.py（手機版會改窄），這裡只給天數
    grid_style = f"--tt-days:{len(days)};grid-template-rows:auto repeat({len(PERIODS)},minmax(46px,auto))"
    return f'<div class="tt-wrap"><div class="ttg" style="{grid_style}">{"".join(cells)}</div></div>', orphans


# ---------- 頁面 ----------
def _tab_overview(data: dict) -> None:
    if not data["courses"]:
        st.info(t("還沒有課程，到「新增時段」填入第一門課吧！", "No courses yet. Add your first one under “Add slot”!"))
        return
    table, orphans = grid_html(data)
    html(table)
    if orphans:
        courses = {c["id"]: c for c in data["courses"]}
        st.caption(t("以下時段不在任何節次內，未顯示在表格：", "These slots fall outside the periods and are not shown: ") + "；".join(
            f"{courses[s['course_id']]['name']} {slot_label(s)}" for s in orphans))


def _tab_add(data: dict) -> None:
    ss = st.session_state
    names = {c["id"]: c["name"] for c in data["courses"]}
    options = sorted(names, key=lambda i: names[i].casefold())

    st.radio(t("新增方式", "How do you want to add it?"), [ADD_AUTO, ADD_MANUAL], key="tt_add_mode", horizontal=True,
             format_func=lambda m: t("自動帶入（搜尋課號 / 課名）", "Auto-fill (search by course no. / name)") if m == ADD_AUTO
             else t("手動輸入", "Manual entry"))
    if ss.tt_add_mode == ADD_AUTO:
        _catalog_lookup()
        return

    # 手動輸入：先選要沿用已填過的課程，還是輸入一門新課程
    if not options:
        ss.tt_src = SRC_NEW
    elif ss.tt_src == SRC_EXIST and ss.tt_course not in options:  # 課程被刪掉等情況 → 改帶入第一門
        ss.tt_course = options[0]
        _on_course_change()
    elif ss.tt_src == SRC_NEW and ss.tt_course != NEW:
        ss.tt_course = NEW
        _on_course_change()
    if options:
        st.radio(t("課程來源", "Course"), [SRC_EXIST, SRC_NEW], key="tt_src", horizontal=True, on_change=_on_src_change,
                 format_func=lambda m: t("選擇已填過的課程", "Pick a course I've added") if m == SRC_EXIST
                 else t("手動輸入新課程", "Enter a new course"))

    with st.container(border=True):
        st.markdown(f"**{icon('book') or '📘'} {t('課程資料', 'Course info')}**", unsafe_allow_html=True)
        if ss.tt_src == SRC_EXIST:
            st.selectbox(t("選擇已填過的課程（會自動帶入資料）", "Pick an existing course (fills in its details)"), options,
                         key="tt_course", format_func=lambda i: names[i], on_change=_on_course_change)
        c1, c2 = st.columns([3, 1])
        c1.text_input(t("課程名稱", "Course name"), key="tt_name", placeholder=t("例如：微積分", "e.g. Calculus"))
        c2.number_input(t("學分", "Credits"), min_value=0.0, max_value=12.0, step=1.0, format="%g", key="tt_credits")
        c3, c4 = st.columns(2)
        c3.text_input(t("授課教授", "Teacher"), key="tt_teacher")
        c4.text_input(t("教室", "Classroom"), key="tt_room")
        st.text_input(t("備註（選填）", "Note (optional)"), key="tt_note")

    with st.container(border=True):
        st.markdown(f"**{icon('clock') or '🕘'} {t('上課時段', 'Class time')}**", unsafe_allow_html=True)
        st.multiselect(t("星期（可複選，同節次的多天一次加入）", "Days (pick several to add them all at once)"), list(range(7)),
                       key="tt_days", format_func=weekday, placeholder=t("選擇星期", "Choose days"))
        _time_inputs("tt")

    st.button(label("add", t("新增這個時段", "Add this slot")), type="primary", on_click=_add_slots, key="tt_add_btn")

    _show_msgs("tt_msgs")
    if ss.tt_src == SRC_EXIST:
        st.caption(t("選已填過的課程時，修改教授 / 學分 / 備註會一併更新該課程；想改課程名稱請到「課程管理」。",
                     "Editing teacher / credits / note of an existing course updates that course; rename courses under “Manage courses”."))


def _time_inputs(prefix: str) -> None:
    """「時段類型」單選 + 節次 / 自訂時間輸入（新增表單與時段編輯框共用同一套元件）。"""
    ss = st.session_state
    _sanitize_periods(prefix)  # 建立節次選單前再保險一次
    st.radio(t("時段類型", "Time type"), [MODE_P, MODE_C], key=f"{prefix}_mode", horizontal=True, format_func=mode_label)
    if ss[f"{prefix}_mode"] == MODE_P:
        fmt = lambda p: t(f"第 {p} 節", f"Period {p}") + f"　{PERIOD_TIME[p][0]}–{PERIOD_TIME[p][1]}"
        s1, s2 = st.columns(2)
        s1.selectbox(t("開始節次", "Start period"), PERIOD_LABELS, key=f"{prefix}_p_start", format_func=fmt,
                     on_change=_on_start_change, args=(prefix,))
        s2.selectbox(t("結束節次", "End period"), PERIOD_LABELS, key=f"{prefix}_p_end", format_func=fmt)
        a, b = _safe_period(ss.get(f"{prefix}_p_start")), _safe_period(ss.get(f"{prefix}_p_end"))
        if _pidx(b) >= _pidx(a):
            st.caption(f"{icon('alarm') or '⏰'} {PERIOD_TIME[a][0]}–{PERIOD_TIME[b][1]}", unsafe_allow_html=True)
    else:
        t1, t2 = st.columns(2)
        t1.time_input(t("開始時間", "Start time"), key=f"{prefix}_c_start", step=300)
        t2.time_input(t("結束時間", "End time"), key=f"{prefix}_c_end", step=300)


# ---------- 課程管理：編輯既有時段 / 新增時段 ----------
def _ed_prefix(eid: str) -> str:
    return f"tt_ed_{eid}"


def _slot_defaults(slot: dict | None, course: dict) -> dict:
    """編輯框的初始值：編輯既有時段帶入原本內容；新增時段用空白表單（教室帶入課程預設教室）。"""
    if slot is None:
        return {"days": [], "mode": MODE_P, "p_start": PERIOD_LABELS[0], "p_end": PERIOD_LABELS[0],
                "c_start": time(8, 0), "c_end": time(9, 0), "room": course.get("room", "")}
    p = slot.get("periods") or []
    valid = (isinstance(p, (list, tuple)) and len(p) == 2
             and all(str(x).strip() in PERIOD_LABELS for x in p))  # 節次資料不完整 → 改用自訂時間
    a = _safe_period(p[0]) if valid else PERIOD_LABELS[0]
    b = _safe_period(p[1], a) if valid else a
    return {"day": int(slot.get("day", 0)) % 7, "mode": MODE_P if valid else MODE_C, "p_start": a, "p_end": b,
            "c_start": _parse_time(slot.get("start"), time(8, 0)), "c_end": _parse_time(slot.get("end"), time(9, 0)),
            "room": slot.get("room", "")}


def _toggle_editor(eid: str, defaults: dict) -> None:
    """按 ✏️ / + Add time slot：展開時重新帶入初始值，再按一次就收合。"""
    ss = st.session_state
    if eid in ss.tt_ed_open:
        ss.tt_ed_open.discard(eid)
        return
    p = _ed_prefix(eid)
    for k, v in defaults.items():
        ss[f"{p}_{k}"] = list(v) if isinstance(v, list) else v
    _sanitize_periods(p)
    ss.tt_ed_open.add(eid)


def _close_editor(eid: str) -> None:
    st.session_state.tt_ed_open.discard(eid)


def _save_slot(eid: str, cid: str, slot_id: str | None) -> None:
    """編輯框的 Save：slot_id 有值 → 更新該時段；None → 依勾選的星期新增時段。"""
    ss = st.session_state
    p = _ed_prefix(eid)
    msgs = ss.setdefault(f"tt_mmsg_{cid}", [])
    when, problem = _slot_time(p)
    if problem:
        msgs.append(("error", problem))
        return
    start, end, periods = when
    room = str(ss.get(f"{p}_room", "")).strip()
    data = load_data()
    if find_course(data, cid) is None:
        msgs.append(("error", t("找不到這門課程，可能已被刪除", "This course no longer exists")))
        ss.tt_ed_open.discard(eid)
        return

    if slot_id:  # 編輯既有時段
        slot = next((s for s in data["slots"] if s.get("id") == slot_id), None)
        if slot is None:
            msgs.append(("error", t("找不到這個時段，可能已被刪除", "This slot no longer exists")))
            ss.tt_ed_open.discard(eid)
            return
        day = int(ss.get(f"{p}_day", slot["day"])) % 7
        if any(s.get("id") != slot_id and s["course_id"] == cid and s["day"] == day and s["start"] == start
               and s["end"] == end for s in data["slots"]):
            msgs.append(("error", t(f"{weekday(day)}已有相同時段", f"{weekday(day)}: the same slot already exists")))
            return
        notes = _overlap_notes(data, cid, day, start, end, skip_id=slot_id)
        slot.update(day=day, periods=periods, start=start, end=end, room=room)
        save_data(data)
        msgs.append(("success", t(f"已更新時段：{slot_label(slot)}", f"Slot updated: {slot_label(slot)}")))
    else:  # 新增時段（可複選星期）
        days = sorted({int(d) % 7 for d in ss.get(f"{p}_days") or []})
        if not days:
            msgs.append(("error", t("請至少選一個星期", "Please choose at least one day")))
            return
        added, notes = [], []
        for d in days:
            if any(s["course_id"] == cid and s["day"] == d and s["start"] == start and s["end"] == end
                   for s in data["slots"]):
                notes.append(t(f"{weekday(d)}已有相同時段，略過", f"{weekday(d)}: same slot already exists, skipped"))
                continue
            notes += _overlap_notes(data, cid, d, start, end)
            data["slots"].append({"id": uuid.uuid4().hex, "course_id": cid, "day": d,
                                  "periods": periods, "start": start, "end": end, "room": room})
            added.append(weekday(d))
        if not added:
            msgs += [("warning", n) for n in notes]
            return
        save_data(data)
        msgs.append(("success", t(f"已新增時段：{'、'.join(added)} {start}–{end}",
                                  f"Added slot: {', '.join(added)} {start}–{end}")))
    msgs += [("warning", n) for n in notes]
    ss.tt_ed_open.discard(eid)  # 儲存成功 → 收合編輯框


def _slot_editor(eid: str, cid: str, course: dict, slot: dict | None) -> None:
    """展開的時段編輯框：元件與「新增時段」分頁的 Class time 區塊相同。"""
    ss = st.session_state
    p = _ed_prefix(eid)
    for k, v in _slot_defaults(slot, course).items():  # 選單沒畫出來時 key 會被清掉 → 補回
        if f"{p}_{k}" not in ss:
            ss[f"{p}_{k}"] = list(v) if isinstance(v, list) else v
    with st.container(border=True, key=f"tt_edbox_{eid}"):
        title = t("編輯時段", "Edit time slot") if slot else t("新增時段", "Add time slot")
        st.markdown(f"**{icon('clock') or '🕘'} {title}**", unsafe_allow_html=True)
        if slot:
            st.selectbox(t("星期", "Day"), list(range(7)), key=f"{p}_day", format_func=weekday)
        else:
            st.multiselect(t("星期（可複選，同節次的多天一次加入）", "Days (pick several to add them all at once)"),
                           list(range(7)), key=f"{p}_days", format_func=weekday, placeholder=t("選擇星期", "Choose days"))
        _time_inputs(p)
        st.text_input(t("教室", "Classroom"), key=f"{p}_room")
        with st.container(horizontal=True, gap="small"):
            st.button(label("save", t("儲存", "Save")), type="primary", key=f"save_slot_{eid}",
                      on_click=_save_slot, args=(eid, cid, slot["id"] if slot else None))
            st.button(t("取消", "Cancel"), key=f"tt_cancel_{eid}", on_click=_close_editor, args=(eid,))


def _tab_manage(data: dict) -> None:
    if not data["courses"]:
        st.info(t("還沒有課程。", "No courses yet."))
        return
    exams = exams_by_course()
    for c in sorted(data["courses"], key=lambda c: c["name"].casefold()):
        cid = c["id"]
        mine = sorted((s for s in data["slots"] if s["course_id"] == cid),
                      key=lambda s: (s["day"], to_min(s["start"])))
        n_exam = (t(f"　·　{len(exams[cid])} 項考試 / 作業", f"　·　{len(exams[cid])} exams / homework")
                  if exams.get(cid) else "")
        cr = float(c.get("credits", 0))
        # 有 key 的 expander：標題的「X slots」數字變了也不會自動收合
        with st.expander(f"{c['name']}　·　" + t(f"{cr:g} 學分　·　{len(mine)} 個時段", f"{cr:g} credits　·　{len(mine)} slots")
                         + n_exam, key=f"tt_exp_{cid}", on_change="rerun"):
            for e in exams.get(cid, []):
                place = f"　{icon('pin')}{esc(e['place'])}" if e.get("place") else ""
                st.markdown(f"{icon('edit') or '📝'} **{esc(e['subject'])}**　{e['datetime'][:16].replace('T', ' ')}{place}",
                            unsafe_allow_html=True)
            with st.form(f"edit_{cid}"):
                f1, f2 = st.columns([3, 1])
                name = f1.text_input(t("課程名稱", "Course name"), c["name"])
                credits = f2.number_input(t("學分", "Credits"), 0.0, 12.0, float(c.get("credits", 0)), 1.0, format="%g")
                teacher = st.text_input(t("授課教授", "Teacher"), c.get("teacher", ""))
                note = st.text_input(t("備註", "Note"), c.get("note", ""))
                if st.form_submit_button(label("save", t("儲存課程資料", "Save course")), key=f"save_course_{cid}") and name.strip():
                    c.update(name=name.strip(), credits=float(credits),
                             teacher=teacher.strip(), note=note.strip())
                    save_data(data)
                    st.rerun()
            for s in mine:
                sid = s["id"]
                l, r = st.columns([6, 2], vertical_alignment="center")
                room = f"　{icon('pin')}{esc(s['room'])}" if s.get("room") else ""
                l.markdown(f"{icon('clock') or '🕘'} {slot_label(s)}{room}", unsafe_allow_html=True)
                # ✏️ 與 🗑️ 放在同一列（水平容器，窄螢幕也不會上下換行）；有圖時文字只放零寬空白，圖示由 CSS 畫上
                with r, st.container(horizontal=True, horizontal_alignment="right", gap="small"):
                    st.button("​" if has("edit") else "✏️", key=f"tt_edslot_{sid}", help=t("編輯這個時段", "Edit this slot"),
                              on_click=_toggle_editor, args=(sid, _slot_defaults(s, c)))
                    deleted = st.button("​" if has("trash") else "🗑️", key=f"del_slot_{sid}",
                                        help=t("刪除這個時段", "Delete this slot"))
                if deleted:
                    data["slots"] = [x for x in data["slots"] if x["id"] != sid]
                    save_data(data)
                    st.session_state.tt_ed_open.discard(sid)
                    st.rerun()
                if sid in st.session_state.tt_ed_open:
                    _slot_editor(sid, cid, c, s)
            new_eid = f"new_{cid}"
            st.button(label("add", t("新增時段", "Add time slot")) if has("add") else "＋ " + t("新增時段", "Add time slot"),
                      key=f"tt_addslot_{cid}", on_click=_toggle_editor, args=(new_eid, _slot_defaults(None, c)))
            if new_eid in st.session_state.tt_ed_open:
                _slot_editor(new_eid, cid, c, None)
            _show_msgs(f"tt_mmsg_{cid}")
            if st.button(label("trash", t("刪除整門課程（含所有時段）", "Delete course (and all its slots)")), key=f"del_course_{cid}"):
                data["courses"] = [x for x in data["courses"] if x["id"] != cid]
                data["slots"] = [x for x in data["slots"] if x["course_id"] != cid]
                save_data(data)
                st.rerun()


def render() -> None:
    hero(t("我的課表", "My Timetable"), t("依學校節次填入課程，同一門課可重複選用", "Fill in courses by school period; reuse a course for more slots"), "calendar")
    _init_state()
    data = load_data()
    # 分頁標籤與「新增這個時段」按鈕的 icon（標籤只能放純文字，icon 用 CSS 畫上）
    html("<style>" + tab_css("tt_tabs", ["calendar", "add", "manage-dates"])
         + before_css(".st-key-tt_add_btn button p", "add")
         + before_css("[class*='st-key-tt_edslot_'] button p", "edit")      # 時段的編輯鈕（只有圖示）
         + before_css("[class*='st-key-tt_addslot_'] button p", "add")      # 課程管理「新增時段」
         + "[class*='st-key-tt_edslot_'] button p::before{margin-right:0}</style>")
    with st.container(key="tt_tabs"):
        tab1, tab2, tab3 = st.tabs([label("calendar", t("我的課表", "My timetable")), label("add", t("新增時段", "Add slot")),
                                    label("manage-dates", t("課程管理", "Manage courses"))])
    with tab1:
        _tab_overview(data)
    with tab2:
        _tab_add(data)
    with tab3:
        _tab_manage(data)


FEATURE = Feature(title="課表", icon="📆", render=render, slug="timetable", ico="calendar",
                  title_en="Timetable")
