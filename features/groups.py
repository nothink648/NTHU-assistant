"""🎯 團體目標：和其他用戶一起設定一個共同目標，把它拆成小目標分給每個人，互相監督進度。

- 資料是所有人共用的，存在 data/groups.json（不是個人資料夾），結構：
  {"groups": {gid: {id, name, goal, deadline, owner, members[uid], code, created,
                    tasks[{id, title, note, assignee, due, done, done_at, created_by, created}],
                    nudges[{id, task, from, to, at, seen}], log[{at, uid, kind, text, to}]}}}
- 用 6 碼邀請碼加入；建立的人是組長，可以修改目標、移除成員、重設邀請碼、解散團體。
- 每個成員都能新增小目標並指派給任何成員；只有負責人能打勾完成。
- 「監督」：所有人都看得到每個人的進度，可以按「提醒」催隊友（同一個小目標每人每小時一次），
  被提醒的人打開 App 時會跳通知，進到這頁會看到是誰提醒了哪一項。
"""
from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, timedelta

import streamlit as st

from config import now_tw, today_tw
from core import auth, celebrate
from core.avatar import GRADIENTS, avatar_html, user_colors
from core.i18n import fmt_day, t
from core.icons import has, icon, label
from core.storage import load_json, save_json
from core.ui import badge, card, empty, esc, fab_css, fab_tip_css, fab_tip_js, html
from features.base import Feature

GROUPS_FILE = "groups.json"
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去掉容易看錯的 0 / O、1 / I
CODE_LEN = 6
MAX_GROUPS = 10      # 每人最多加入幾個團體
MAX_MEMBERS = 30
MAX_TASKS = 200
NAME_MAX, GOAL_MAX, TASK_MAX, NOTE_MAX = 30, 200, 60, 300
LOG_KEEP = 60
NUDGE_GAP = timedelta(hours=1)
GRP_FAB_PX = 62  # 「新增小目標」浮動按鈕在電腦版的直徑（手機一律 42px，見 core/ui.py 的 fab_css）
DONE, TODO, LATE = "#2E9E6A", "#6C63FF", "#E5486F"

_CSS = """<style>
/* 最上方的漸層大卡：團體名稱、目標、進度圈、統計 */
.grp-hero{position:relative;overflow:hidden;color:#fff;border-radius:22px;padding:18px 20px 16px;margin:0 0 16px;
  background:linear-gradient(135deg,#6C63FF 0%,#A24FE0 52%,#FF6F91 100%);box-shadow:0 14px 34px rgba(124,84,230,.35);
  animation:grpIn .45s var(--ease) both}
.grp-hero::before,.grp-hero::after{content:"";position:absolute;border-radius:50%;pointer-events:none}
.grp-hero::before{width:190px;height:190px;right:-60px;top:-80px;background:rgba(255,255,255,.16)}
.grp-hero::after{width:130px;height:130px;left:-45px;bottom:-70px;background:rgba(255,214,102,.25)}
.grp-hero>*{position:relative;z-index:1}
.grp-hero .top{display:flex;align-items:center;gap:14px}
.grp-hero .ttl{flex:1;min-width:0;font-size:1.3rem;font-weight:800;line-height:1.3;word-break:break-word}
.grp-hero .ttl .ico{width:1.15em;height:1.15em;margin-right:6px;vertical-align:-.18em}
.grp-hero .goal{margin:6px 0 0;opacity:.95;white-space:pre-wrap;line-height:1.5;font-size:.95rem}
.grp-hero .ring{flex:none;width:76px;height:76px;border-radius:50%;display:grid;place-items:center;
  box-shadow:0 6px 18px rgba(60,20,120,.3)}
.grp-hero .ring b{width:60px;height:60px;border-radius:50%;display:flex;align-items:center;justify-content:center;
  background:rgba(70,30,140,.45);font-size:1.2rem;font-weight:800}
.grp-hero .ring small{font-size:.7rem;margin-left:1px;opacity:.85}
.grp-hero .chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.grp-hero .chip{display:inline-flex;align-items:center;gap:4px;padding:3px 10px;border-radius:999px;font-size:.78rem;
  font-weight:600;background:rgba(255,255,255,.2);border:1px solid rgba(255,255,255,.3)}
.grp-hero .chip .ico{width:1em;height:1em}
.grp-hero .chip.hot{background:#FFD166;color:#5A3300;border-color:transparent}
.grp-hero .chip.ok{background:#7CF0B0;color:#0B4A2C;border-color:transparent}
.grp-hero .avs{display:flex;align-items:center;margin-top:12px}
.grp-hero .avs .avatar{margin-left:-8px;border:2px solid rgba(255,255,255,.9);box-shadow:0 2px 6px rgba(0,0,0,.18)}
.grp-hero .avs .avatar:first-child{margin-left:0}
.grp-hero .avs .more{margin-left:6px;font-size:.8rem;font-weight:700;opacity:.9}
.grp-hero .stats{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:12px}
.grp-hero .stat{background:rgba(255,255,255,.16);border-radius:14px;padding:8px 10px;font-size:.75rem;line-height:1.3}
.grp-hero .stat b{display:block;font-size:1.3rem}
.grp-hero .stat i{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:5px}
.grp-hero .grp-bar{background:rgba(255,255,255,.25);height:9px;margin:12px 0 0}
.grp-hero .grp-bar>i{background:linear-gradient(90deg,#FFE08A,#fff)}
@keyframes grpIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@keyframes grpShine{0%{transform:translateX(-100%)}60%,100%{transform:translateX(220%)}}
@keyframes grpWiggle{0%,100%{transform:rotate(0)}20%{transform:rotate(-14deg)}40%{transform:rotate(12deg)}60%{transform:rotate(-6deg)}}
/* 成員卡：每個人一個代表色（--mc / --mc2，跟頭像底色同一組，在 render 時依成員產生） */
:is([class*="st-key-grp_m_"],[class*="st-key-grp_pm_"]){position:relative;overflow:hidden;
  border-color:color-mix(in srgb,var(--mc,#6C63FF) 38%,transparent)!important;
  background:linear-gradient(135deg,color-mix(in srgb,var(--mc,#6C63FF) 13%,transparent),
    color-mix(in srgb,var(--mc2,#B39DFF) 3%,transparent) 70%)!important;animation:grpIn .4s var(--ease) both}
:is([class*="st-key-grp_m_"],[class*="st-key-grp_pm_"])::before{content:"";position:absolute;left:0;top:0;bottom:0;
  width:5px;background:linear-gradient(var(--mc,#6C63FF),var(--mc2,#B39DFF))}
.grp-who .nm{color:color-mix(in srgb,var(--mc,currentColor) 70%,currentColor)}
.grp-who .cnt{padding:2px 9px;border-radius:999px;font-weight:700;opacity:1!important;
  color:color-mix(in srgb,var(--mc,#6C63FF) 75%,currentColor);background:color-mix(in srgb,var(--mc,#6C63FF) 16%,transparent)}
.grp-who .avatar{box-shadow:0 0 0 3px color-mix(in srgb,var(--mc,#6C63FF) 30%,transparent)}
[class*="st-key-grp_r_"]{border-radius:10px;transition:background .2s ease}
[class*="st-key-grp_r_"]:hover{background:color-mix(in srgb,var(--mc,#6C63FF) 8%,transparent)}
.st-key-grp_free{border:2px dashed rgba(224,138,30,.55)!important;background:rgba(224,138,30,.07)!important}
.grp-bar{height:8px;border-radius:8px;background:var(--line);overflow:hidden;margin:10px 0 4px}
.grp-bar>i{position:relative;overflow:hidden;display:block;height:100%;border-radius:8px;
  background:linear-gradient(90deg,var(--mc,#6C63FF),var(--mc2,#2E9E6A));transition:width .5s var(--ease)}
.grp-bar>i::after{content:"";position:absolute;inset:0;transform:translateX(-100%);
  background:linear-gradient(90deg,transparent,rgba(255,255,255,.55),transparent);animation:grpShine 2.4s ease-in-out .6s 2}
.grp-bar.sm{height:5px;margin:6px 0 0}
.grp-who{display:flex;align-items:center;gap:10px}
.grp-who .nm{font-weight:700}
.grp-who .grow{flex:1;min-width:0}
.grp-who .cnt{font-size:.8rem;opacity:.7;white-space:nowrap}
.grp-task{display:flex;align-items:center;gap:8px;min-height:2.3rem;line-height:1.35}
.grp-task.done .tt{text-decoration:line-through;opacity:.55}
.grp-task .dot{flex:none;width:10px;height:10px;border-radius:50%;border:2px solid var(--mc,var(--acc))}
.grp-task.done .dot{background:#2E9E6A;border-color:#2E9E6A}
.grp-note{margin:-6px 0 8px 28px;font-size:.8rem;line-height:1.45}
.grp-note .nt{opacity:.8;white-space:pre-wrap;word-break:break-word}
.grp-note .nt .ico{width:.95em;height:.95em;margin-right:2px;opacity:.8}
.grp-note .by{opacity:.55}
.grp-log{font-size:.85rem;line-height:1.5;margin:0;padding-left:1.1rem}
.grp-log li{margin:2px 0}
.grp-log .muted{font-size:.75rem}
.grp-nudge{border-left:4px solid #E08A1E;background:linear-gradient(135deg,rgba(255,170,60,.22),rgba(229,72,111,.10))!important}
.grp-nudge .bell{display:inline-block;margin-right:6px;animation:grpWiggle 1.6s ease-in-out 3}
.grp-nudge ul{margin:6px 0 0;padding-left:1.1rem}
/* 一個小目標一列：手機上也不要把右邊的按鈕擠到下一行 */
[class*="st-key-grp_r_"] [data-testid="stHorizontalBlock"]{flex-wrap:nowrap!important;gap:8px}
[class*="st-key-grp_r_"] [data-testid="stColumn"]:first-child{flex:1 1 auto!important;min-width:0!important;width:auto!important}
[class*="st-key-grp_r_"] [data-testid="stColumn"]:not(:first-child){flex:0 0 auto!important;min-width:0!important;width:auto!important}
/* 期限：小目標右邊的純文字（過期變紅）；⋮ 選單按鈕是小圓鈕 */
.grp-due{font-size:.8rem;opacity:.65;white-space:nowrap;text-align:right}
.grp-due.late{color:#E5484D;opacity:1;font-weight:700}
[class*="st-key-grp_r_"] [class*="st-key-grp_more_"] button{min-height:2rem;width:2rem;padding:0;border-radius:50%}
[class*="st-key-grp_more_"] button div[aria-hidden="true"]{display:none}  /* 只留 ⋮，不要後面的展開箭頭 */
[class*="st-key-grp_r_"] [data-testid="stMarkdownContainer"]:has(>:is(.grp-due,.grp-task)){margin-bottom:0}  /* 去掉 Markdown 預設的 -1rem，日期才會跟標題同一高度 */
[class*="st-key-grp_r_"] button{min-height:2.1rem;padding:2px 12px}
@media (prefers-reduced-motion:reduce){
  .grp-hero,[class*="st-key-grp_m_"],[class*="st-key-grp_pm_"],.grp-bar>i::after,.grp-nudge .bell{animation:none!important}
}
@media (max-width:640px){
  .grp-hero{padding:16px 16px 14px;border-radius:18px}
  .grp-hero .ttl{font-size:1.15rem}
  .grp-hero .ring{width:64px;height:64px}.grp-hero .ring b{width:50px;height:50px;font-size:1rem}
  [class*="st-key-grp_r_"] button{width:2.4rem;padding:0}
  [class*="st-key-grp_r_"] button p{font-size:0}
  [class*="st-key-grp_r_"] button p::before{margin-right:0;width:18px!important;height:18px!important}
}
</style>"""


# ---------- 資料 ----------
def _load() -> dict:
    data = load_json(GROUPS_FILE, {})
    data = data if isinstance(data, dict) else {}
    groups = data.get("groups")
    data["groups"] = groups if isinstance(groups, dict) else {}
    return data


def _ok_group(g) -> bool:
    """手動改壞的資料直接略過，不讓整頁當掉。"""
    return isinstance(g, dict) and isinstance(g.get("members"), list) and bool(g.get("id")) and bool(g.get("name"))


def _norm(g: dict) -> dict:
    for k in ("tasks", "nudges", "log"):
        if not isinstance(g.get(k), list):
            g[k] = []
    g["tasks"] = [x for x in g["tasks"] if isinstance(x, dict) and x.get("id") and x.get("title")]
    return g


def my_groups(uid: str) -> list[dict]:
    gs = [_norm(g) for g in _load()["groups"].values() if _ok_group(g) and uid in g["members"]]
    return sorted(gs, key=lambda g: g.get("created", ""))


def _now() -> str:
    return now_tw().isoformat(timespec="seconds")


def _log(g: dict, uid: str, kind: str, text: str = "", to: str = "") -> None:
    g["log"].append({"at": _now(), "uid": uid, "kind": kind, "text": text, "to": to})
    g["log"] = g["log"][-LOG_KEEP:]


def _new_code(data: dict) -> str:
    used = {g.get("code") for g in data["groups"].values() if isinstance(g, dict)}
    while True:
        code = "".join(secrets.choice(CODE_CHARS) for _ in range(CODE_LEN))
        if code not in used:
            return code


def _edit(uid: str, gid: str, fn, owner_only: bool = False):
    """讀檔 → 確認是成員（或組長）→ 交給 fn 修改 → 存檔。fn 回傳訊息；回傳 (成功, 訊息)。

    每次操作都重新讀檔，其他成員剛剛做的修改不會被蓋掉。
    """
    data = _load()
    g = data["groups"].get(gid)
    if not _ok_group(g) or uid not in g["members"]:
        return False, t("找不到這個團體，可能已被解散或你已不是成員", "Group not found. It may have been deleted, or you're no longer a member")
    if owner_only and g.get("owner") != uid:
        return False, t("只有組長可以這樣做", "Only the group owner can do that")
    _norm(g)
    res = fn(data, g)
    if isinstance(res, tuple):  # fn 自己判斷失敗：(False, 訊息)，不存檔
        return res
    save_json(GROUPS_FILE, data)
    return True, res


def _clean(text: str, limit: int) -> str:
    return " ".join((text or "").split())[:limit]


def create_group(uid: str, name: str, goal: str, deadline: date | None) -> tuple[str | None, str]:
    name = _clean(name, NAME_MAX)
    if not name:
        return None, t("請輸入團體名稱", "Please enter a group name")
    data = _load()
    if sum(1 for g in data["groups"].values() if _ok_group(g) and uid in g["members"]) >= MAX_GROUPS:
        return None, t(f"最多只能加入 {MAX_GROUPS} 個團體", f"You can be in at most {MAX_GROUPS} groups")
    gid = uuid.uuid4().hex
    g = {"id": gid, "name": name, "goal": (goal or "").strip()[:GOAL_MAX],
         "deadline": deadline.isoformat() if deadline else "", "owner": uid, "members": [uid],
         "code": _new_code(data), "created": _now(), "tasks": [], "nudges": [], "log": []}
    _log(g, uid, "create")
    data["groups"][gid] = g
    save_json(GROUPS_FILE, data)
    return gid, t(f"已建立「{name}」，把邀請碼分享給隊友吧", f"Created “{name}”. Share the invite code with your teammates")


def join_group(uid: str, code: str) -> tuple[str | None, str]:
    code = "".join((code or "").split()).upper()
    data = _load()
    g = next((g for g in data["groups"].values() if _ok_group(g) and g.get("code") == code), None) if code else None
    if not g:
        return None, t("邀請碼不正確，請再確認一次", "That invite code doesn't match any group")
    if uid in g["members"]:
        return g["id"], t(f"你已經在「{g['name']}」裡了", f"You're already in “{g['name']}”")
    if len(g["members"]) >= MAX_MEMBERS:
        return None, t(f"這個團體已經滿了（{MAX_MEMBERS} 人）", f"This group is full ({MAX_MEMBERS} members)")
    if sum(1 for x in data["groups"].values() if _ok_group(x) and uid in x["members"]) >= MAX_GROUPS:
        return None, t(f"最多只能加入 {MAX_GROUPS} 個團體", f"You can be in at most {MAX_GROUPS} groups")
    _norm(g)
    g["members"].append(uid)
    _log(g, uid, "join")
    save_json(GROUPS_FILE, data)
    return g["id"], t(f"已加入「{g['name']}」", f"Joined “{g['name']}”")


def add_task(uid: str, gid: str, title: str, assignee: str, due: date | None, note: str = ""):
    title = _clean(title, TASK_MAX)
    note = (note or "").strip()[:NOTE_MAX]  # 備註保留換行（可以寫多行說明）

    def fn(data, g):
        if not title:
            return False, t("請輸入小目標內容", "Please describe the task")
        if len(g["tasks"]) >= MAX_TASKS:
            return False, t(f"一個團體最多 {MAX_TASKS} 個小目標", f"A group can have at most {MAX_TASKS} tasks")
        who = assignee if assignee in g["members"] else ""
        g["tasks"].append({"id": uuid.uuid4().hex, "title": title, "note": note, "assignee": who,
                           "due": due.isoformat() if due else "", "done": False, "done_at": "",
                           "created_by": uid, "created": _now()})
        _log(g, uid, "add", title, who)
        return t(f"已新增小目標：{title}", f"Task added: {title}")
    return _edit(uid, gid, fn)


def _task(g: dict, tid: str) -> dict | None:
    return next((x for x in g["tasks"] if x["id"] == tid), None)


def set_done(uid: str, gid: str, tid: str, done: bool):
    def fn(data, g):
        task = _task(g, tid)
        if not task:
            return False, t("這個小目標已被刪除", "This task was deleted")
        if task.get("assignee") != uid:
            return False, t("只有負責人可以打勾", "Only the person assigned can check this off")
        task["done"], task["done_at"] = done, _now() if done else ""
        if done:  # 做完了：別人對這一項的提醒就不用再顯示
            for n in g["nudges"]:
                if n.get("task") == tid:
                    n["seen"] = True
            celebrate.ask()  # 畫面重畫後在右下角放一次拍手貓
        _log(g, uid, "done" if done else "undo", task["title"])
        return (t(f"完成「{task['title']}」，太棒了！", f"Finished “{task['title']}”. Nice work!") if done
                else t(f"已把「{task['title']}」改回未完成", f"Marked “{task['title']}” as not done"))
    return _edit(uid, gid, fn)


def claim_task(uid: str, gid: str, tid: str):
    def fn(data, g):
        task = _task(g, tid)
        if not task or task.get("assignee") in g["members"]:
            return False, t("這個小目標已經有人負責了", "Someone has already taken this task")
        task["assignee"] = uid
        _log(g, uid, "claim", task["title"])
        return t(f"你負責「{task['title']}」", f"You took “{task['title']}”")
    return _edit(uid, gid, fn)


def _can_edit(uid: str, g: dict, task: dict) -> bool:
    """建立者、負責人、組長可以修改或刪除小目標。"""
    return uid in (task.get("created_by"), task.get("assignee"), g.get("owner"))


def update_task(uid: str, gid: str, tid: str, title: str, assignee: str, due: date | None, note: str = ""):
    title = _clean(title, TASK_MAX)
    note = (note or "").strip()[:NOTE_MAX]

    def fn(data, g):
        task = _task(g, tid)
        if not task:
            return False, t("這個小目標已被刪除", "This task was deleted")
        if not _can_edit(uid, g, task):
            return False, t("只有建立者、負責人或組長可以修改", "Only the creator, the assignee or the owner can edit this")
        if not title:
            return False, t("請輸入小目標內容", "Please describe the task")
        who = assignee if assignee in g["members"] else ""
        if who != task.get("assignee"):  # 換人負責：改回未完成，舊的提醒也不用了
            task["done"], task["done_at"] = False, ""
            g["nudges"] = [n for n in g["nudges"] if n.get("task") != tid]
        task.update(title=title, note=note, assignee=who, due=due.isoformat() if due else "")
        _log(g, uid, "edit_task", title)
        return t(f"已更新「{title}」", f"Updated “{title}”")
    return _edit(uid, gid, fn)


def delete_task(uid: str, gid: str, tid: str):
    def fn(data, g):
        task = _task(g, tid)
        if not task:
            return False, t("這個小目標已被刪除", "This task was deleted")
        if not _can_edit(uid, g, task):
            return False, t("只有建立者、負責人或組長可以刪除", "Only the creator, the assignee or the owner can delete this")
        g["tasks"].remove(task)
        g["nudges"] = [n for n in g["nudges"] if n.get("task") != tid]
        _log(g, uid, "delete", task["title"])
        return t(f"已刪除「{task['title']}」", f"Deleted “{task['title']}”")
    return _edit(uid, gid, fn)


def nudge(uid: str, gid: str, tid: str):
    def fn(data, g):
        task = _task(g, tid)
        to = (task or {}).get("assignee")
        if not task or task.get("done") or to not in g["members"] or to == uid:
            return False, t("這一項不需要提醒", "No need to nudge for this one")
        now = now_tw()
        for n in g["nudges"]:
            if n.get("task") == tid and n.get("from") == uid:
                try:
                    if now - datetime.fromisoformat(n["at"]) < NUDGE_GAP:
                        return False, t("剛剛已經提醒過了，晚一點再催吧", "You just nudged them. Give it a little time")
                except (KeyError, ValueError):
                    pass
        g["nudges"].append({"id": uuid.uuid4().hex, "task": tid, "from": uid, "to": to, "at": _now(), "seen": False})
        g["nudges"] = g["nudges"][-200:]
        _log(g, uid, "nudge", task["title"], to)
        return t(f"已提醒 {auth.username(to)}", f"Nudged {auth.username(to)}")
    return _edit(uid, gid, fn)


def dismiss_nudges(uid: str, gid: str):
    def fn(data, g):
        for n in g["nudges"]:
            if n.get("to") == uid:
                n["seen"] = True
        return ""
    return _edit(uid, gid, fn)


def update_group(uid: str, gid: str, name: str, goal: str, deadline: date | None):
    name = _clean(name, NAME_MAX)

    def fn(data, g):
        if not name:
            return False, t("請輸入團體名稱", "Please enter a group name")
        g["name"], g["goal"] = name, (goal or "").strip()[:GOAL_MAX]
        g["deadline"] = deadline.isoformat() if deadline else ""
        _log(g, uid, "edit")
        return t("已更新團體目標", "Group goal updated")
    return _edit(uid, gid, fn, owner_only=True)


def reset_code(uid: str, gid: str):
    def fn(data, g):
        g["code"] = _new_code(data)
        return t(f"新的邀請碼：{g['code']}（舊的已失效）", f"New invite code: {g['code']} (the old one no longer works)")
    return _edit(uid, gid, fn, owner_only=True)


def _drop_member(g: dict, member: str) -> None:
    """成員離開：他的小目標變成「沒人負責」，給其他人認領；組長離開就交給下一位。"""
    g["members"].remove(member)
    for task in g["tasks"]:
        if task.get("assignee") == member:
            task["assignee"] = ""
    g["nudges"] = [n for n in g["nudges"] if member not in (n.get("to"), n.get("from"))]
    if g.get("owner") == member and g["members"]:
        g["owner"] = g["members"][0]


def remove_member(uid: str, gid: str, member: str):
    def fn(data, g):
        if member == uid or member not in g["members"]:
            return False, t("無法移除這位成員", "Can't remove this member")
        _drop_member(g, member)
        _log(g, uid, "remove", "", member)
        return t(f"已移除 {auth.username(member)}", f"Removed {auth.username(member)}")
    return _edit(uid, gid, fn, owner_only=True)


def leave_group(uid: str, gid: str):
    def fn(data, g):
        _drop_member(g, uid)
        if not g["members"]:  # 最後一個人離開：團體一起刪掉
            del data["groups"][gid]
        else:
            _log(g, uid, "leave")
        return t(f"已離開「{g['name']}」", f"Left “{g['name']}”")
    return _edit(uid, gid, fn)


def delete_group(uid: str, gid: str):
    def fn(data, g):
        del data["groups"][gid]
        return t(f"已解散「{g['name']}」", f"Deleted “{g['name']}”")
    return _edit(uid, gid, fn, owner_only=True)


def unseen_nudges(uid: str, groups: list[dict] | None = None) -> list[tuple[dict, dict]]:
    """還沒看過的提醒：[(團體, 提醒)]。"""
    out = []
    for g in groups if groups is not None else my_groups(uid):
        tasks = {x["id"]: x for x in g["tasks"]}
        for n in g["nudges"]:
            task = tasks.get(n.get("task"))
            if n.get("to") == uid and not n.get("seen") and task and not task.get("done"):
                out.append((g, n))
    return out


def notify(uid: str) -> None:
    """每次開啟 App 時，有人提醒你就跳一次通知（每個瀏覽器分頁只跳一次）。"""
    ss = st.session_state
    if ss.get("grp_notified"):
        return
    ss.grp_notified = True
    try:
        n = len(unseen_nudges(uid))
    except Exception:  # 通知只是附加功能，資料有問題也不能讓其他頁面當掉
        return
    if n:
        st.toast(t(f"有 {n} 則團體目標的提醒等你處理", f"You have {n} nudge(s) from your groups"), icon=":material/notifications:")


# ---------- 畫面 ----------
def _flash(res: tuple[bool, str]) -> None:
    ok, msg = res
    if msg:
        st.session_state.grp_flash = (ok, msg)


def _act(fn, *args) -> None:
    """按鈕 / 勾選框的 callback：執行操作，結果留到重畫時用 toast 顯示。"""
    _flash(fn(*args))


def _names(g: dict) -> dict[str, str]:
    names = auth.usernames()
    return {u: names.get(u, t("（已刪除的帳號）", "(deleted account)")) for u in g["members"]}


def _pick_name(names: dict[str, str]):
    """選單用的名字：同名的成員後面加編號（Streamlit 的下拉選單遇到一樣的文字會分不清是誰）。"""
    seen: dict[str, int] = {}
    label = {}
    for u, n in names.items():
        seen[n] = seen.get(n, 0) + 1
        label[u] = n if list(names.values()).count(n) == 1 else f"{n} ({seen[n]})"
    return lambda u: label.get(u, u)


def _bar(done: int, total: int, cls: str = "") -> str:
    pct = round(done / total * 100) if total else 0
    return f'<div class="grp-bar {cls}"><i style="width:{pct}%"></i></div>'


def _deadline_chip(iso: str, all_done: bool) -> str:
    """漸層大卡上的期限小膠囊：快到期（3 天內）或過期時用黃色提醒。"""
    if not iso:
        return ""
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return ""
    left = (d - today_tw()).days
    when = fmt_day(d, year=d.year != today_tw().year)
    if all_done:
        text, hot = t(f"{when} 截止", f"Due {when}"), False
    elif left < 0:
        text, hot = t(f"已過期（{when}）", f"Overdue ({when})"), True
    else:
        text = t("今天截止", "Due today") if left == 0 else t(f"剩 {left} 天（{when}）", f"{left} days left ({when})")
        hot = left <= 3
    return f'<span class="chip {"hot" if hot else ""}">{icon("hourglass")} {esc(text)}</span>'


def _start(uid: str) -> None:
    """建立新團體 / 用邀請碼加入。"""
    tab_new, tab_join = st.tabs([t("建立團體", "Create a group"), t("用邀請碼加入", "Join with a code")])
    with tab_new, st.form("grp_new", clear_on_submit=True):
        name = st.text_input(t("團體名稱", "Group name"), max_chars=NAME_MAX,
                             placeholder=t("例如：資料結構期末專題", "e.g. Data Structures final project"))
        goal = st.text_area(t("共同目標", "Shared goal"), max_chars=GOAL_MAX, height=80,
                            placeholder=t("例如：12/20 前完成並上台報告", "e.g. Finish and present by Dec 20"))
        deadline = st.date_input(t("目標期限（選填）", "Deadline (optional)"), value=None, min_value=today_tw())
        if st.form_submit_button(t("建立", "Create"), type="primary"):
            gid, msg = create_group(uid, name, goal, deadline)
            if gid:
                st.session_state.grp_cur = gid
                _flash((True, msg))
                st.rerun()
            st.error(msg)
    with tab_join, st.form("grp_join", clear_on_submit=True):
        code = st.text_input(t("邀請碼", "Invite code"), max_chars=CODE_LEN + 4, placeholder="ABC123",
                             help=t("請組長到「團體設定」裡複製邀請碼給你", "Ask the group owner for the code shown on their group page"))
        if st.form_submit_button(t("加入", "Join"), type="primary"):
            gid, msg = join_group(uid, code)
            if gid:
                st.session_state.grp_cur = gid
                _flash((True, msg))
                st.rerun()
            st.error(msg)


def _header(g: dict, names: dict) -> None:
    """最上方的漸層大卡：名稱、共同目標、進度圈、期限 / 成員、成員頭像、完成 / 進行中 / 逾期統計。"""
    tasks = g["tasks"]
    done = sum(1 for x in tasks if x.get("done"))
    today = today_tw().isoformat()
    late = sum(1 for x in tasks if not x.get("done") and x.get("due") and x["due"] < today)
    all_done = bool(tasks) and done == len(tasks)
    pct = round(done / len(tasks) * 100) if tasks else 0
    goal = f'<div class="goal">{esc(g["goal"])}</div>' if g.get("goal") else ""
    state = (f'<span class="chip ok">{icon("party")} {t("全部完成！", "All done!")}</span>' if all_done else "")
    ring = (f'<div class="ring" style="background:conic-gradient(#FFE08A 0deg,#fff {pct * 3.6:.0f}deg,'
            f'rgba(255,255,255,.22) {pct * 3.6:.0f}deg)"><b>{pct}<small>%</small></b></div>')
    shown = g["members"][:6]
    avs = "".join(avatar_html(m, names[m], 30) for m in shown)
    more = f'<span class="more">+{len(g["members"]) - len(shown)}</span>' if len(g["members"]) > len(shown) else ""
    stat = lambda n, zh, en, c: (f'<div class="stat"><b>{n}</b><i style="background:{c}"></i>{t(zh, en)}</div>')  # noqa: E731
    html(f'<div class="grp-hero"><div class="top"><div class="ttl">{icon("goal")}{esc(g["name"])}</div>{ring}</div>'
         f'{goal}<div class="chips">{state}{_deadline_chip(g.get("deadline", ""), all_done)}'
         f'<span class="chip">{icon("person")} {t(f"{len(names)} 位成員", f"{len(names)} members")}</span></div>'
         f'<div class="avs">{avs}{more}</div>'
         f'<div class="stats">{stat(done, "已完成", "Done", "#7CF0B0")}'
         f'{stat(len(tasks) - done - late, "進行中", "In progress", "#FFE08A")}'
         f'{stat(late, "已逾期", "Overdue", "#FF9BB0")}</div>{_bar(done, len(tasks))}</div>')


def _member_colors(order: list[str], prefix: str) -> None:
    """依成員產生代表色：.st-key-{prefix}{i} 設定 --mc / --mc2，卡片的色條、進度條、圓點都會跟著變；順便錯開進場動畫。"""
    colors, used = [], set()
    for m in order:  # 同一團體裡盡量不重複：撞色就往後找沒用過的那組
        c = user_colors(m)
        if c in used and len(used) < len(GRADIENTS):
            i = GRADIENTS.index(c)
            c = next(GRADIENTS[(i + k) % len(GRADIENTS)] for k in range(1, len(GRADIENTS))
                     if GRADIENTS[(i + k) % len(GRADIENTS)] not in used)
        used.add(c)
        colors.append(c)
    rules = "".join(f".st-key-{prefix}{i}{{--mc:{a};--mc2:{b};animation-delay:{min(i, 8) * 60}ms}}"
                    for i, (a, b) in enumerate(colors))
    html(f"<style>{rules}</style>")


def _nudges_box(uid: str, g: dict, names: dict) -> None:
    mine = unseen_nudges(uid, [g])
    if not mine:
        return
    tasks = {x["id"]: x for x in g["tasks"]}
    items = "".join(f'<li><b>{esc(names.get(n["from"], "?"))}</b> {t("提醒你完成", "reminded you about")} '
                    f'「{esc(tasks[n["task"]]["title"])}」</li>' for _, n in mine)
    html(card(f'<div class="card-title"><span class="bell">⏰</span>{t("隊友在催你了！", "Your teammates are waiting on you!")}</div><ul>{items}</ul>',
              "grp-nudge"))
    st.button(t("知道了", "Got it"), key="grp_seen", on_click=_act, args=(dismiss_nudges, uid, g["id"]))


def _task_row(uid: str, g: dict, task: dict, names: dict, mine: bool) -> None:
    tid, done = task["id"], bool(task.get("done"))
    due = ""
    if task.get("due"):
        try:
            d = date.fromisoformat(task["due"])
            late = not done and d < today_tw()
            tip = t("已過期限", "Past due") if late else t("期限", "Due")
            due = f'<div class="grp-due{" late" if late else ""}" title="{tip}">{fmt_day(d)}</div>'
        except ValueError:
            pass
    can_edit = _can_edit(uid, g, task)
    can_nudge = not mine and not done and task.get("assignee") in g["members"]
    with st.container(key=f"grp_r_{tid}"):
        _task_cols(uid, g, task, names, mine, due, can_edit, can_nudge)
    extra = _task_extra(task, names)
    if extra:
        html(extra)


def _task_extra(task: dict, names: dict) -> str:
    """小目標下方的小字：備註，以及別人分配給你時顯示「由 X 分配」。"""
    by = task.get("created_by")
    who = (f'<span class="by">{t(f"由 {names[by]} 分配", f"Assigned by {names[by]}")}</span>'
           if by and by != task.get("assignee") and by in names else "")
    note = f'<div class="nt">{icon("edit") or "📝"} {esc(task["note"])}</div>' if task.get("note") else ""
    return f'<div class="grp-note">{note}{who}</div>' if note or who else ""


def _task_cols(uid, g, task, names, mine, due, can_edit, can_nudge) -> None:
    """一列：小目標（自己的是勾選框）｜期限（純文字）｜⋮ 選單（修改 / 刪除；別人的小目標還有提醒）。"""
    tid, done = task["id"], bool(task.get("done"))
    c1, c2, c3 = st.columns([6, 2, 1], vertical_alignment="center")
    with c1:
        if mine:
            st.checkbox(f"{task['title']}", value=done, key=f"grp_chk_{tid}",
                        on_change=_act, args=(set_done, uid, g["id"], tid, not done))
        else:
            html(f'<div class="grp-task {"done" if done else ""}"><span class="dot"></span>'
                 f'<span class="tt">{esc(task["title"])}</span></div>')
    with c2:
        if due:
            html(due)
    with c3:
        if can_edit or can_nudge:
            _task_menu(uid, g, task, names, can_edit, can_nudge)


def _task_menu(uid: str, g: dict, task: dict, names: dict, can_edit: bool, can_nudge: bool) -> None:
    tid = task["id"]
    with st.popover("", icon=":material/more_vert:", type="tertiary", key=f"grp_more_{tid}",
                    help=t("更多動作", "More actions")):
        if can_nudge:
            st.button(label("alarm", t("提醒", "Nudge")), key=f"grp_nudge_{tid}", width="stretch",
                      help=t(f"提醒 {names.get(task['assignee'], '')} 完成這一項", "Remind them to finish this"),
                      on_click=_act, args=(nudge, uid, g["id"], tid))
        if can_edit:
            # 不能在選單裡直接開視窗（選單一關，視窗也跟著消失）：先記下要改哪一個，畫完整頁後由 _open_edit 打開
            st.button(label("edit", t("修改", "Edit")), key=f"grp_edit_{tid}", width="stretch",
                      on_click=st.session_state.__setitem__, args=("grp_editing", tid))
            st.button(label("trash", t("刪除", "Delete")), key=f"grp_del_{tid}", width="stretch",
                      help=t("刪除這個小目標", "Delete this task"),
                      on_click=_act, args=(delete_task, uid, g["id"], tid))


def _open_edit(uid: str, g: dict, names: dict) -> None:
    """⋮ 選單按了「修改」：打開修改視窗（只開這一次；儲存後整頁重畫就會關掉）。"""
    task = _task(g, st.session_state.pop("grp_editing", None) or "")
    if task and _can_edit(uid, g, task):
        st.dialog(t("修改小目標", "Edit task"))(_edit_dialog)(uid, g, task, names)


def _edit_dialog(uid: str, g: dict, task: dict, names: dict) -> None:
    tid, members = task["id"], g["members"]
    try:
        due0 = date.fromisoformat(task["due"]) if task.get("due") else None
    except ValueError:
        due0 = None
    with st.form(f"grp_ed_form_{tid}", border=False):
        title = st.text_input(t("小目標", "Task"), task["title"], max_chars=TASK_MAX, key=f"grp_ed_t_{tid}")
        c1, c2 = st.columns(2)
        assignee = c1.selectbox(t("負責人", "Assigned to"), members, format_func=_pick_name(names),
                                index=members.index(task["assignee"]) if task.get("assignee") in members else 0,
                                key=f"grp_ed_w_{tid}")
        due = c2.date_input(t("期限（選填）", "Due (optional)"), value=due0, key=f"grp_ed_d_{tid}")
        note = st.text_area(t("備註（選填）", "Note (optional)"), task.get("note", ""), max_chars=NOTE_MAX, height=80,
                            key=f"grp_ed_n_{tid}")
        if st.form_submit_button(t("儲存", "Save"), type="primary", width="stretch"):
            ok, msg = update_task(uid, g["id"], tid, title, assignee, due, note)
            if ok:
                _flash((ok, msg))
                st.rerun()  # 整頁重畫，順便關閉視窗
            st.error(msg)


def _members(uid: str, g: dict, names: dict) -> None:
    order = [uid] + [m for m in g["members"] if m != uid]  # 自己排第一個
    _member_colors(order, "grp_m_")
    for i, m in enumerate(order):
        tasks = [x for x in g["tasks"] if x.get("assignee") == m]
        done = sum(1 for x in tasks if x.get("done"))
        tags = (badge(t("組長", "Owner"), "#E08A1E") if g.get("owner") == m else "") + \
               (badge(t("我", "Me"), TODO) if m == uid else "")
        count = (t(f"{done}/{len(tasks)} 完成", f"{done}/{len(tasks)} done") if tasks
                 else t("還沒有小目標", "No tasks yet"))
        with st.container(border=True, key=f"grp_m_{i}"):
            html(f'<div class="grp-who">{avatar_html(m, names[m], 40)}<div class="grow">'
                 f'<span class="nm">{esc(names[m])}</span> {tags}{_bar(done, len(tasks), "sm")}</div>'
                 f'<span class="cnt">{count}</span></div>')
            for task in sorted(tasks, key=lambda x: (bool(x.get("done")), x.get("due") or "9999", x.get("created", ""))):
                _task_row(uid, g, task, names, mine=m == uid)

    free = [x for x in g["tasks"] if x.get("assignee") not in g["members"]]
    if free:
        with st.container(border=True, key="grp_free"):
            html(f'<div class="card-title">🙋 {t("沒人負責的小目標", "Unassigned tasks")}</div>')
            for task in free:
                c1, c2 = st.columns([5, 2], vertical_alignment="center")
                c1.markdown(esc(task["title"]))
                c2.button(t("我來負責", "I'll take it"), key=f"grp_claim_{task['id']}", width="stretch",
                          on_click=_act, args=(claim_task, uid, g["id"], task["id"]))


def _task_form(uid: str, g: dict, names: dict, kp: str, who: str | None = None) -> None:
    """新增 / 分配小目標的表單：小目標、負責人（有給 who 就固定給他）、期限、備註。kp：元件 key 的前綴。"""
    with st.form(f"{kp}_form", clear_on_submit=True, border=False):
        title = st.text_input(t("小目標", "Task"), max_chars=TASK_MAX, key=f"{kp}_t",
                              placeholder=t("例如：整理參考文獻、做簡報第 3–5 頁", "e.g. Collect references, slides 3–5"))
        if who is None:
            c1, c2 = st.columns(2)
            assignee = c1.selectbox(t("負責人", "Assigned to"), g["members"], format_func=_pick_name(names),
                                    index=g["members"].index(uid), key=f"{kp}_w")
            due = c2.date_input(t("期限（選填）", "Due (optional)"), value=None, key=f"{kp}_d")
        else:
            assignee = who
            due = st.date_input(t("期限（選填）", "Due (optional)"), value=None, key=f"{kp}_d")
        note = st.text_area(t("備註（選填）", "Note (optional)"), max_chars=NOTE_MAX, height=80, key=f"{kp}_n",
                            placeholder=t("例如：參考上週的會議紀錄、記得附圖表", "e.g. See last week's notes; include charts"))
        if st.form_submit_button(t("新增", "Add") if who is None else t("分配", "Assign"), type="primary",
                                 width="stretch"):
            ok, msg = add_task(uid, g["id"], title, assignee, due, note)
            if ok:
                _flash((ok, msg))
                st.rerun()  # 整頁重畫（在彈出視窗裡也會順便關閉視窗）
            st.error(msg)


def _add_dialog(uid: str, g: dict, names: dict) -> None:
    _task_form(uid, g, names, "grp_add")


def _add_fab(uid: str, g: dict, names: dict) -> None:
    """右下角浮動按鈕（跟餐廳頁的「新增餐廳」一樣）：按了跳出新增小目標視窗。樣式在 render() 的 fab_css。"""
    if st.button(t("新增小目標", "Add a task") if has("add") else "➕", key="grp_add_fab",
                 help=t(f"新增小目標到「{g['name']}」", f"Add a task to “{g['name']}”")):
        st.dialog(t("新增小目標", "Add a task"))(_add_dialog)(uid, g, names)


_LOG_TEXT = {  # kind -> (中文, 英文)；{who} 是做這件事的人、{task} 是小目標、{to} 是對象
    "create": ("{who} 建立了團體", "{who} created the group"),
    "join": ("{who} 加入了團體", "{who} joined"),
    "add": ("{who} 新增「{task}」給 {to}", "{who} added “{task}” for {to}"),
    "done": ("{who} 完成了「{task}」", "{who} finished “{task}”"),
    "undo": ("{who} 把「{task}」改回未完成", "{who} reopened “{task}”"),
    "claim": ("{who} 認領了「{task}」", "{who} took “{task}”"),
    "delete": ("{who} 刪除了「{task}」", "{who} deleted “{task}”"),
    "edit_task": ("{who} 修改了「{task}」", "{who} edited “{task}”"),
    "nudge": ("{who} 提醒 {to} 完成「{task}」", "{who} nudged {to} about “{task}”"),
    "edit": ("{who} 修改了團體目標", "{who} edited the group goal"),
    "remove": ("{who} 將 {to} 移出團體", "{who} removed {to}"),
    "leave": ("{who} 離開了團體", "{who} left"),
}


def _activity(g: dict) -> None:
    names = auth.usernames()
    nobody = t("沒人", "nobody")
    rows = []
    for e in reversed(g["log"][-30:]):
        tpl = _LOG_TEXT.get(e.get("kind"))
        if not tpl:
            continue
        text = t(*tpl).format(who=f"<b>{esc(names.get(e.get('uid'), '?'))}</b>", task=esc(e.get("text", "")),
                              to=esc(names.get(e.get("to"), nobody)))
        try:
            at = datetime.fromisoformat(e["at"])
            when = f"{fmt_day(at)} {at:%H:%M}"
        except (KeyError, ValueError):
            when = ""
        rows.append(f'<li>{text} <span class="muted">{when}</span></li>')
    html(f'<ul class="grp-log">{"".join(rows)}</ul>' if rows else empty("📭", t("還沒有動態", "Nothing yet")))


def _roster(uid: str, g: dict, names: dict) -> None:
    """側邊面板「組員」：每個人的頭像、進度、還沒做完的小目標，以及「分配」按鈕（直接指派小目標給他）。"""
    order = [uid] + [m for m in g["members"] if m != uid]
    _member_colors(order, "grp_pm_")
    for i, m in enumerate(order):
        tasks = [x for x in g["tasks"] if x.get("assignee") == m]
        done = sum(1 for x in tasks if x.get("done"))
        todo = [x for x in tasks if not x.get("done")]
        tags = (badge(t("組長", "Owner"), "#E08A1E") if g.get("owner") == m else "") + \
               (badge(t("我", "Me"), TODO) if m == uid else "")
        count = (t(f"{done}/{len(tasks)} 完成", f"{done}/{len(tasks)} done") if tasks
                 else t("還沒有小目標", "No tasks yet"))
        left = "".join(f"<li>{esc(x['title'])}</li>" for x in todo[:4])
        more = (f'<li class="muted">{t(f"還有 {len(todo) - 4} 項", f"{len(todo) - 4} more")}</li>'
                if len(todo) > 4 else "")
        with st.container(border=True, key=f"grp_pm_{i}"):
            html(f'<div class="grp-who">{avatar_html(m, names[m], 36)}<div class="grow">'
                 f'<span class="nm">{esc(names[m])}</span> {tags}{_bar(done, len(tasks), "sm")}</div>'
                 f'<span class="cnt">{count}</span></div>'
                 + (f'<ul class="grp-todo">{left}{more}</ul>' if left else ""))
            with st.popover(t(f"分配小目標給 {names[m]}", f"Assign a task to {names[m]}"), icon=":material/add_task:",
                            key=f"grp_as_{i}", width="stretch"):
                _task_form(uid, g, names, f"grp_as_{i}", who=m)


def _manage(uid: str, g: dict, names: dict) -> None:
    owner = g.get("owner") == uid
    html(f'<div class="grp-sec">{t("邀請碼", "Invite code")}</div>')
    st.caption(t("把邀請碼傳給隊友，他們在「用邀請碼加入」輸入就能加入", "Share this code. Teammates enter it under “Join with a code”"))
    st.code(g["code"], language=None)
    if owner:
        if st.button(t("重設邀請碼", "Reset invite code"), key="grp_recode",
                     help=t("舊的邀請碼會失效，已加入的成員不受影響", "The old code stops working; current members stay")):
            _flash(reset_code(uid, g["id"]))
            st.rerun()
        html(f'<div class="grp-sec">{t("團體目標", "Group goal")}</div>')
        with st.form("grp_edit", border=False):
            name = st.text_input(t("團體名稱", "Group name"), g["name"], max_chars=NAME_MAX)
            goal = st.text_area(t("共同目標", "Shared goal"), g.get("goal", ""), max_chars=GOAL_MAX, height=80)
            try:
                old = date.fromisoformat(g["deadline"]) if g.get("deadline") else None
            except ValueError:
                old = None
            deadline = st.date_input(t("目標期限（選填）", "Deadline (optional)"), value=old)
            if st.form_submit_button(t("儲存", "Save"), type="primary"):
                _flash(update_group(uid, g["id"], name, goal, deadline))
                st.rerun()
        others = [m for m in g["members"] if m != uid]
        if others:
            html(f'<div class="grp-sec">{t("成員管理", "Members")}</div>')
            who = st.selectbox(t("移除成員", "Remove a member"), others, format_func=_pick_name(names), key="grp_rm_who")
            if st.button(t("移除", "Remove"), key="grp_rm"):
                _flash(remove_member(uid, g["id"], who))
                st.rerun()
    html(f'<div class="grp-sec">{t("離開 / 解散", "Leave / delete")}</div>')
    if owner:
        sure = st.checkbox(t("我確定要解散這個團體（所有人的小目標都會刪除）", "Yes, delete this group and everyone's tasks"),
                           key="grp_del_sure")
        if st.button(t("解散團體", "Delete group"), key="grp_delete", disabled=not sure):
            _flash(delete_group(uid, g["id"]))
            st.rerun()
        if len(g["members"]) > 1:
            st.caption(t("組長離開時，組長身分會自動交給下一位成員", "If you leave, ownership passes to the next member"))
    sure_leave = st.checkbox(t("我確定要離開（我的小目標會變成沒人負責）", "Yes, leave (my tasks become unassigned)"),
                             key="grp_leave_sure")
    if st.button(t("離開團體", "Leave group"), key="grp_leave", disabled=not sure_leave):
        _flash(leave_group(uid, g["id"]))
        st.rerun()


PANEL_TABS = {"members": ("組員", "Members"), "activity": ("最近動態", "Activity"), "settings": ("設定與邀請碼", "Settings")}


def _set_panel(open_: bool) -> None:
    st.session_state.grp_panel = open_


def _pick_group(key: str) -> None:
    st.session_state.grp_cur = st.session_state[key]


def _panel(uid: str, groups: list[dict]) -> dict | None:
    """右側滑出的「我的團體」面板：切換團體、建立 / 加入團體，以及目前團體的組員（可分配小目標）、最近動態、設定與邀請碼。

    沒打開時只畫一個貼在畫面右邊的「我的團體」按鈕；打開後面板用 CSS 固定在右側（見 _PANEL_CSS）。
    回傳目前選取的團體（沒有團體時回傳 None）。
    目前選取的團體存在 grp_cur（不是元件 key）：面板收起時下拉選單不會畫出來，Streamlit 會清掉元件的值。
    """
    ss = st.session_state
    by_id = {g["id"]: g for g in groups}
    if ss.get("grp_cur") not in by_id:
        ss.grp_cur = groups[0]["id"] if groups else None
    g = by_id.get(ss.grp_cur)
    if not ss.get("grp_panel"):
        st.button(label("person", t("我的團體", "My groups")), key="grp_panel_btn", on_click=_set_panel, args=(True,),
                  help=t("切換 / 建立 / 加入團體，查看組員、分配小目標、最近動態與團體設定",
                         "Switch, create or join groups; members, task assignment, activity and settings"))
        return g
    with st.container(key="grp_panel"):
        with st.container(key="grp_r_head"):  # grp_r_ 開頭：沿用「手機上也不換行」的樣式
            c1, c2 = st.columns([4, 1], vertical_alignment="center")
        c1.markdown(f"**{t('我的團體', 'My groups')}**")
        c2.button(t("關閉", "Close"), icon=":material/close:", key="grp_panel_close", on_click=_set_panel, args=(False,),
                  help=t("收起面板", "Close panel"))
        if groups:
            ss.grp_pick = ss.grp_cur  # 下拉選單與目前團體同步
            st.selectbox(t("我的團體", "My groups"), list(by_id), format_func=lambda i: by_id[i]["name"], key="grp_pick",
                         on_change=_pick_group, args=("grp_pick",), label_visibility="collapsed")
        with st.popover(t("建立 / 加入團體", "Create / join"), icon=":material/group_add:", width="stretch"):
            _start(uid)
        with st.container(key="grp_cheer_row"):
            celebrate.toggle()  # 「特殊任務完成獎勵」開關：完成小目標時的拍手貓
        if not g:
            return None
        names = _names(g)
        fmt = lambda k: t(*PANEL_TABS[k])  # noqa: E731
        try:
            tab = st.segmented_control(t("面板內容", "Panel"), list(PANEL_TABS), format_func=fmt, default="members",
                                       required=True, key="grp_panel_tab", label_visibility="collapsed",
                                       width="stretch")
        except (AttributeError, TypeError):  # 舊版 Streamlit 沒有 segmented_control
            tab = st.radio(t("面板內容", "Panel"), list(PANEL_TABS), format_func=fmt, horizontal=True,
                           key="grp_panel_tab", label_visibility="collapsed")
        if tab == "activity":
            _activity(g)
        elif tab == "settings":
            _manage(uid, g, names)
        else:
            _roster(uid, g, names)
    return g


_PANEL_CSS = """<style>
/* 右邊緣的「組員」按鈕：直式小標籤，貼在畫面右側中間 */
.st-key-grp_panel_btn{position:fixed!important;right:0;top:42%;z-index:998;width:auto!important}
.st-key-grp_panel_btn button{writing-mode:vertical-rl;min-height:0;padding:14px 8px;border-radius:14px 0 0 14px;
  border:none;background:linear-gradient(180deg,#6C63FF,#A24FE0 60%,#FF6F91);color:#fff;letter-spacing:2px;font-weight:700;
  box-shadow:-6px 8px 22px rgba(108,99,255,.38);transition:padding .2s ease}
.st-key-grp_panel_btn button:hover{padding-right:12px;color:#fff}
.st-key-grp_panel_btn button p::before{margin:0 0 6px 0!important;transform:rotate(0)}
body:has([role='dialog']) .st-key-grp_panel_btn,body:has([data-testid='stPopoverBody']) .st-key-grp_panel_btn{display:none}
/* 面板本體：固定在右側、Streamlit 頂部列下方，可以自己捲動 */
.st-key-grp_panel{position:fixed!important;top:3.75rem;right:0;bottom:0;z-index:1000;width:min(400px,92vw)!important;
  overflow-y:auto;overscroll-behavior:contain;padding:14px 16px calc(24px + env(safe-area-inset-bottom));
  background:var(--card-bg);
  border-left:1px solid var(--line);border-radius:18px 0 0 0;box-shadow:-14px 0 36px rgba(0,0,0,.28);
  animation:grpSlide .28s var(--ease) both}
@supports not (color:hsl(from red h s l)){.st-key-grp_panel{backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px)}}
@keyframes grpSlide{from{transform:translateX(100%);opacity:.4}to{transform:none;opacity:1}}
.grp-sec{font-weight:700;font-size:.9rem;color:var(--acc-text);margin:14px 0 2px}
.grp-todo{margin:8px 0 2px;padding-left:3.2rem;font-size:.85rem;line-height:1.45}
.grp-todo .muted{list-style:none;margin-left:-1rem}
/* 大螢幕：主畫面往左讓出面板的位置，不會被蓋住 */
@media (min-width:1100px){body:has(.st-key-grp_panel) :is(.block-container,[data-testid='stMainBlockContainer']){padding-right:424px!important}}
/* 關閉鈕只留 X 圖示；分頁選取色改成主題紫（Streamlit 預設是紅色） */
.st-key-grp_panel_close button{float:right;width:2.4rem;min-height:2.4rem;padding:0}
.st-key-grp_panel_close button [data-testid='stMarkdownContainer']{display:none}
.st-key-grp_panel_tab button[aria-checked='true']{color:var(--acc-text)!important;border-color:var(--acc)!important;
  background:var(--acc-soft)!important}
@media (max-width:640px){
  .st-key-grp_panel_btn button{padding:10px 4px;letter-spacing:1px}
  .st-key-grp_panel_btn button p{font-size:.78rem}
  .st-key-grp_panel_btn button p::before{width:15px!important;height:15px!important}
  /* 內容右邊留出按鈕的寬度，按鈕不會蓋住卡片右側的文字與按鈕 */
  body:has(.st-key-grp_panel_btn) :is(.block-container,[data-testid='stMainBlockContainer']){padding-right:2.4rem!important}
  body:has([data-testid='stSidebar'][aria-expanded='true']) :is(.st-key-grp_panel_btn,.st-key-grp_panel){display:none}
}
</style>"""


def render() -> None:
    ss = st.session_state
    uid = ss.get("auth_uid")
    html(_CSS)
    # 新增小目標的浮動鈕：level=1 跟餐廳頁一樣往上抬一格，避開 Streamlit Cloud 右下角的「Manage app」；面板打開時藏起來
    html(_PANEL_CSS.replace("\n", "").replace(
        "</style>", fab_css("grp_add_fab", "add", level=1, size=GRP_FAB_PX)
        + fab_tip_css("grp_add_fab", t("新增小目標", "Add a task"), size=GRP_FAB_PX)
        + "body:has(.st-key-grp_panel) .st-key-grp_add_fab{display:none}</style>"))
    fab_tip_js("grp_add_fab")  # 電腦版：滑過按鈕再離開後收起提示（放在前面，位置固定）
    if "grp_flash" in ss:
        ok, msg = ss.pop("grp_flash")
        st.toast(msg, icon=":material/check_box:" if ok else ":material/error:")

    groups = my_groups(uid)
    if not groups:
        ss.setdefault("grp_panel", True)  # 還沒有團體：直接打開右側面板，讓人建立或加入
    g = _panel(uid, groups)
    if not g:
        html(card(empty("🎯", t("你還沒有加入任何團體：在右側「我的團體」建立一個，或輸入隊友給你的邀請碼",
                                "You're not in a group yet. Use “My groups” on the right to create one or enter a teammate's code"))))
        return
    names = _names(g)
    _header(g, names)
    if g["tasks"] and all(x.get("done") for x in g["tasks"]) and not ss.get(f"grp_cheer_{g['id']}"):
        ss[f"grp_cheer_{g['id']}"] = True
        st.balloons()
    _nudges_box(uid, g, names)
    _add_fab(uid, g, names)
    _members(uid, g, names)
    _open_edit(uid, g, names)
    celebrate.play()  # 剛打勾完成小目標：右下角放一次拍手貓


FEATURE = Feature(title="團體目標", icon="🎯", render=render, slug="groups", ico="goal", title_en="Group Goals")
