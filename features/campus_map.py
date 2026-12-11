"""🗺️ 校園地圖：
- 互動地圖：類 Google 地圖的 3D 校園地圖（static/maps/campus_map.html），可搜尋 / 點選大樓、
  算步行或騎車的路線與時間；預設帶入「下一堂課」的大樓。資料由 tools/build_campus_map.py 從 OpenStreetMap 產生。
- 3D 校園導覽：把清華 3D 校園導覽嵌入頁面，直接在介面裡操作。
- 2D 校園道路圖：static/maps/campus_roads.jpg，可滾輪 / 按鈕縮放、拖曳移動、雙擊放大。
"""
from __future__ import annotations

import json
import re
import urllib.parse
from pathlib import Path

import streamlit as st

from config import now_tw
from core.devtools import skew_ms
from core.i18n import is_en, lang, t, tr
from core.ui import hero, static_page
from features.base import Feature
from features.timetable import to_min, today_classes

MAP_URL = "https://3dcampusguide.nthu.edu.tw/?openExternalBrowser=1"
ROADS_FILE = Path(__file__).resolve().parent.parent / "static" / "maps" / "campus_roads.jpg"
ROADS_URL = "app/static/maps/campus_roads.jpg"  # 相對網址（開頭不加 /，Streamlit Cloud 才找得到）；需 config.toml 開 enableStaticServing
CAMPUS_FILE = Path(__file__).resolve().parent.parent / "static" / "maps" / "campus.json"
VIEW_FILE = CAMPUS_FILE.with_name("campus_map.html")
VIEW_URL = "app/static/maps/campus_map.html"  # 用獨立網址（不用 HTML 字串的 srcdoc：MapLibre 在 srcdoc 裡圖磚會卡住）
# 課表教室代碼（catalog 的「綜二203」、自己輸入的「台達館105」）→ 地圖上的大樓（campus.json 的中文名稱）
ROOM_ALIASES = {
    "竹師教育學院大樓": ["教院", "竹師", "教育學院"],
    "人文社會學院": ["人社", "人Ｃ", "人Ｂ", "人C", "人B", "人文社會"],
    "台積館": ["台積"],
    "教育館": ["教育館", "教"],
    "第一綜合大樓（行政大樓）": ["綜一", "綜合一館", "行政大樓"],
    "第二綜合大樓": ["綜二", "綜合二館"],
    "第三綜合大樓": ["綜三", "綜合三館"],
    "第四綜合大樓": ["綜四", "綜合四館"],
    "台達館": ["台達"],
    "生命科學一館": ["生一", "生科一", "生命科學一"],
    "生命科學二館": ["生二", "生科二", "生命科學二"],
    "工程一館": ["工一", "工程一"],
    "工程三館": ["工三", "工程三"],
    "材料科技館（工程四館）": ["材料", "工四", "工程四"],
    "工科館": ["工科"],
    "化工館": ["化工"],
    "化學館": ["化學", "化"],
    "生醫工程與環境科學館": ["醫環"],
    "劉炯朗館（資電館）": ["炯朗", "資電", "劉炯朗"],
    "物理館": ["物理", "普實", "物"],
    "校友體育館": ["校友"],
    "旺宏館（總圖書館）": ["旺宏", "圖書館", "總圖", "學習資源中心"],
    "綠色低碳能源大樓": ["綠能"],
    "新體育館": ["體育館", "體適能"],
    "桌球館": ["桌球"],
    "清華實驗室": ["清實", "清華實驗室"],
    "游泳池": ["游泳"],
    "實齋": ["實齋"],
    "生物科技館": ["生技", "生物科技"],
    "風雲樓": ["風雲"],
    "水木生活中心": ["水木"],
    "創新育成中心 2": ["育成"],
}
NAV_KEY = "map_nav_cur"  # 目前要導航過去的大樓 id（見 interactive_map）
OFF_MAP = ("南大", "南")  # 南大校區不在這張地圖上
SIZES = {"小": 480, "中": 650, "大": 850}  # 視窗高度（px）
SIZES_EN = {"小": "Small", "中": "Medium", "大": "Large"}
# 2D 道路圖檢視器裡的文字（英文介面時替換）
VIEWER_EN = {"清華校園道路圖": "NTHU campus road map", "放大": "Zoom in", "縮小": "Zoom out", "整張顯示": "Fit",
             "滾輪 / ＋－ 縮放　·　拖曳移動　·　雙擊放大": "Scroll / ＋－ to zoom　·　drag to move　·　double-click to zoom in"}

# 2D 地圖檢視器：純前端的縮放 / 拖曳，不需重新執行 Python
VIEWER = """
<style>
  html,body{margin:0;height:100%;font-family:"Source Sans Pro",sans-serif}
  #wrap{position:relative;width:100%;height:100%;overflow:hidden;cursor:grab;touch-action:none;
        background:#f6f6f6;border-radius:16px}
  #wrap.drag{cursor:grabbing}
  #img{position:absolute;left:0;top:0;transform-origin:0 0;user-select:none;-webkit-user-drag:none;will-change:transform}
  .tools{position:absolute;right:12px;top:12px;display:flex;flex-direction:column;gap:6px;z-index:2}
  .tools button{width:38px;height:38px;border:none;border-radius:12px;background:rgba(255,255,255,.92);
        box-shadow:0 4px 14px rgba(30,20,90,.18);font-size:20px;font-weight:700;color:#5a52e0;cursor:pointer}
  .tools button:hover{background:#6C63FF;color:#fff}
  .hint{position:absolute;left:12px;bottom:12px;padding:4px 10px;border-radius:999px;font-size:12px;
        background:rgba(0,0,0,.55);color:#fff;pointer-events:none;transition:opacity .4s}
  /* 深色主題：跟隨外層 app（讀外層背景亮度）。掃描道路圖本身是淺色紙圖，只調整外框與縮放鈕 */
  html.dark #wrap{background:#1b1c24}
  html.dark .tools button{background:rgba(42,44,56,.95);color:#b9b2ff;box-shadow:0 4px 14px rgba(0,0,0,.5)}
  html.dark .tools button:hover{background:#6C63FF;color:#fff}
</style>
<script>
  // 以外層 app（Streamlit 主題）背景亮度判斷深 / 淺色；srcdoc iframe 與外層同網域，讀得到 parent
  (function(){try{var d=parent.document;if(!d)return;
    var el=d.querySelector('[data-testid="stAppViewContainer"]')||d.querySelector('.stApp')||d.body,node=el,bg=getComputedStyle(el).backgroundColor;
    while(node&&(bg==="rgba(0, 0, 0, 0)"||bg==="transparent")){node=node.parentElement;if(node)bg=getComputedStyle(node).backgroundColor;}
    var m=bg&&bg.match(/[0-9.]+/g);
    if(m&&(0.299*+m[0]+0.587*+m[1]+0.114*+m[2])<128)document.documentElement.classList.add("dark");
  }catch(e){}})();
</script>
<div id="wrap">
  <img id="img" src="__SRC__" alt="清華校園道路圖" draggable="false">
  <div class="tools">
    <button id="zin" title="放大">＋</button>
    <button id="zout" title="縮小">－</button>
    <button id="fit" title="整張顯示">⤢</button>
  </div>
  <div class="hint" id="hint">滾輪 / ＋－ 縮放　·　拖曳移動　·　雙擊放大</div>
</div>
<script>
const wrap = document.getElementById('wrap'), img = document.getElementById('img');
let s = 1, x = 0, y = 0, minS = 0.1;
const apply = () => { img.style.transform = `translate(${x}px,${y}px) scale(${s})`; };
const clamp = () => {  // 不讓地圖整張被拖出視窗
  const W = wrap.clientWidth, H = wrap.clientHeight, w = img.naturalWidth * s, h = img.naturalHeight * s;
  x = w <= W ? (W - w) / 2 : Math.min(0, Math.max(W - w, x));
  y = h <= H ? (H - h) / 2 : Math.min(0, Math.max(H - h, y));
};
const fit = () => {
  minS = Math.min(wrap.clientWidth / img.naturalWidth, wrap.clientHeight / img.naturalHeight);
  s = minS; x = 0; y = 0; clamp(); apply();
};
const zoomAt = (f, cx, cy) => {
  const ns = Math.min(4, Math.max(minS, s * f));
  x = cx - (cx - x) * ns / s; y = cy - (cy - y) * ns / s; s = ns; clamp(); apply();
};
const center = () => [wrap.clientWidth / 2, wrap.clientHeight / 2];
img.onload = fit; if (img.complete) fit();
window.addEventListener('resize', fit);
wrap.addEventListener('wheel', e => {
  e.preventDefault(); const r = wrap.getBoundingClientRect();
  zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
}, {passive: false});
wrap.addEventListener('dblclick', e => { const r = wrap.getBoundingClientRect(); zoomAt(1.8, e.clientX - r.left, e.clientY - r.top); });
document.getElementById('zin').onclick = e => { e.stopPropagation(); zoomAt(1.4, ...center()); };
document.getElementById('zout').onclick = e => { e.stopPropagation(); zoomAt(1 / 1.4, ...center()); };
document.getElementById('fit').onclick = e => { e.stopPropagation(); fit(); };
document.querySelectorAll('.tools button').forEach(b => b.addEventListener('dblclick', e => e.stopPropagation()));
// 拖曳（滑鼠與觸控）；兩指縮放
const pts = new Map(); let last = null, pinch = null;
wrap.addEventListener('pointerdown', e => {
  if (e.target.closest('.tools')) return;
  wrap.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]);
  last = [e.clientX, e.clientY]; wrap.classList.add('drag');
});
wrap.addEventListener('pointermove', e => {
  if (!pts.has(e.pointerId)) return;
  pts.set(e.pointerId, [e.clientX, e.clientY]);
  if (pts.size === 2) {
    const [a, b] = [...pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
    const r = wrap.getBoundingClientRect();
    if (pinch) zoomAt(d / pinch, (a[0] + b[0]) / 2 - r.left, (a[1] + b[1]) / 2 - r.top);
    pinch = d; return;
  }
  x += e.clientX - last[0]; y += e.clientY - last[1]; last = [e.clientX, e.clientY]; clamp(); apply();
});
const up = e => { pts.delete(e.pointerId); pinch = null; if (!pts.size) wrap.classList.remove('drag');
                  else last = [...pts.values()][0]; };
wrap.addEventListener('pointerup', up); wrap.addEventListener('pointercancel', up);
setTimeout(() => { document.getElementById('hint').style.opacity = 0; }, 4000);
</script>
"""


@st.cache_data(show_spinner=False)
def _places(mtime: float) -> dict[str, str]:
    """{大樓中文名稱: id}（mtime：資料檔更新後重新讀）。"""
    data = json.loads(CAMPUS_FILE.read_text(encoding="utf-8"))
    return {p["zh"]: p["id"] for p in data["places"]}


def places() -> dict[str, str]:
    return _places(CAMPUS_FILE.stat().st_mtime) if CAMPUS_FILE.exists() else {}


def room_place(room: str) -> str | None:
    """教室 → 大樓 id；南大校區回傳 "off"；認不出來回傳 None。"""
    room = re.sub(r"\s+", "", room or "")
    room = re.sub(r"^[A-Za-z][A-Za-z0-9.&-]*?(?=[一-鿿])", "", room)  # 'GENII綜二203' → '綜二203'
    if not room:
        return None
    best = max(((a, zh) for zh, als in ROOM_ALIASES.items() for a in [zh, *als] if room.startswith(a)),
               key=lambda x: len(x[0]), default=None)
    if best is None:
        return "off" if room.startswith(OFF_MAP) else None
    return places().get(best[1])


def map_strings() -> dict[str, str]:
    """互動地圖裡的文字（中文 / 英文，印尼文、越南文由英文翻譯）。"""
    zh_en = {
        "search": ("搜尋大樓，例如 台達館、綜二", "Search buildings, e.g. Delta, General Building II"),
        "clear": ("清除", "Clear"), "north": ("朝北", "Face north"), "locate": ("我的位置", "My location"),
        "noLib": ("地圖元件載入失敗，請檢查網路後重新整理。", "Couldn't load the map library. Check your connection and reload."),
        "noGL": ("這個瀏覽器不支援 WebGL，無法顯示 3D 地圖，請改用「2D 校園道路圖」。",
                 "This browser doesn't support WebGL, so the 3D map can't be shown. Try the 2D road map."),
        "noData": ("地圖資料載入失敗，請重新整理。", "Couldn't load the map data. Please reload."),
        "noMatch": ("找不到符合的大樓", "No matching buildings"),
        "cTeach": ("教學研究", "Teaching"), "cLib": ("圖書館", "Library"), "cFood": ("餐飲", "Food"),
        "cDorm": ("宿舍", "Dorms"), "cSport": ("運動", "Sports"), "cAdmin": ("行政服務", "Services"),
        "cOther": ("其他", "Other"), "cats": ("依分類瀏覽", "Browse by category"),
        "floors": ("{n} 層樓", "{n} floors"), "directions": ("路線", "Directions"), "asStart": ("設為起點", "Start here"),
        "presetHint": ("已幫你選好下一堂課的大樓，按「路線」看要走多久。",
                       "Your next class's building is selected. Tap Directions to see how long it takes."),
        "choose": ("選擇大樓…", "Choose a building…"), "myLoc": ("我的位置", "My location"),
        "pickDest": ("選擇要去的大樓（也可以直接點地圖上的大樓）", "Choose where to go (or tap a building on the map)"),
        "pickOrigin": ("選擇起點：用「我的位置」，或直接點地圖上的大樓",
                       "Choose a start: use My location, or tap a building on the map"),
        "walk": ("步行", "Walk"), "bike": ("腳踏車", "Bike"), "swap": ("起點終點互換", "Swap start and end"),
        "min": ("分鐘", "min"), "arrive": ("約 {t} 抵達", "arrive ≈ {t}"),
        "onTime": ("來得及！{t} 上課，還有約 {n} 分鐘", "You'll make it: class at {t}, about {n} min to spare"),
        "late": ("{t} 上課，現在出發會晚約 {n} 分鐘", "Class at {t}: leaving now you'll be about {n} min late"),
        "walkHint": ("以步行每分鐘約 75 公尺估算，走校內步道（樓梯較慢）。",
                     "Estimated at ~75 m/min on campus paths (stairs are slower)."),
        "bikeHint": ("以每分鐘約 220 公尺估算，避開樓梯，含停車 1 分鐘。",
                     "Estimated at ~220 m/min avoiding stairs, plus 1 min to park."),
        "same": ("起點和終點是同一棟大樓", "Start and destination are the same building"),
        "locating": ("正在取得你的位置…（請允許瀏覽器使用位置）",
                     "Getting your location… (allow location access in the browser)"),
        "farAway": ("你目前不在校園附近，請改選一棟大樓當起點。", "You're not near campus. Choose a building as the start instead."),
        "noRoute": ("找不到路線", "No route found"),
        "navHint": ("正在用你目前的位置導航；也可以在上面改選起點。",
                    "Directions from your current location; you can change the start above."),
    }
    return {k: t(zh, en) for k, (zh, en) in zh_en.items()}


def class_targets() -> tuple[list[dict], dict | None, list[str]]:
    """今天的課 → ([{id, name, room, start, when}], 下一堂（還沒結束、找得到大樓）, 在南大校區的課名)。"""
    now = now_tw()
    cur = now.hour * 60 + now.minute
    out, nxt, off = [], None, []
    for s, c in today_classes(now):
        pid = room_place(s.get("room", ""))
        if pid == "off" and to_min(s["end"]) > cur:
            off.append(c["name"])
        if not pid or pid == "off":
            continue
        live = to_min(s["start"]) <= cur < to_min(s["end"])
        item = {"id": pid, "name": c["name"], "room": s.get("room", ""), "start": s["start"],
                "when": (t("上課中", "Now") if live else s["start"]) + f"–{s['end']}"}
        out.append(item)
        if nxt is None and to_min(s["end"]) > cur:
            nxt = item
    return out, nxt, off


def interactive_map(height: int) -> None:
    if not CAMPUS_FILE.exists() or not VIEW_FILE.exists():
        st.warning(t("找不到地圖資料，請執行 tools/build_campus_map.py", "Map data missing; run tools/build_campus_map.py"))
        return
    classes, nxt, off = class_targets()
    if off:
        st.info(t(f"{'、'.join(off)} 在南大校區，不在這張地圖上，可以看「公車班表」的南大校區路線。",
                  f"{', '.join(off)}: on the Nanda campus, which isn't on this map. See the Nanda shuttle in Bus schedule."))
    # 從別的頁面（例如體育場館）帶著目的地過來：直接開始導航。留在這頁的期間（換視窗大小等）都保留，
    # 離開地圖頁時由 app.py 清掉
    ss = st.session_state
    if "map_nav" in ss:
        ss[NAV_KEY] = ss.pop("map_nav")
    nav = ss.get(NAV_KEY) if ss.get(NAV_KEY) in places().values() else None
    cfg = {"lang": lang() if is_en() else "zh", "s": map_strings(), "alias": ROOM_ALIASES, "classes": classes,
           "preset": None if nav else nxt, "nav": nav, "skew": skew_ms(), "data": f"campus.json?v={int(CAMPUS_FILE.stat().st_mtime)}"}
    ver = int(max(CAMPUS_FILE.stat().st_mtime, VIEW_FILE.stat().st_mtime))
    # 設定放在 # 後面（不會送到伺服器）；語言或課表改變時網址跟著變，iframe 會重新載入
    static_page(f"{VIEW_URL}?v={ver}#{urllib.parse.quote(json.dumps(cfg, ensure_ascii=False))}", height=height)
    st.caption(t("地圖資料 © OpenStreetMap 貢獻者，底圖 OpenFreeMap。時間為估算，實際依步行速度與路況而定。",
                 "Map data © OpenStreetMap contributors, base map by OpenFreeMap. Times are estimates."))


def render() -> None:
    hero(t("校園地圖", "Campus Map"), t("互動地圖與路線　·　3D 校園導覽　·　2D 道路圖",
                                        "Interactive map & directions　·　3D tour　·　2D road map"), "map")

    c1, c2 = st.columns([3, 1], vertical_alignment="center")
    size = c1.radio(t("視窗大小", "Window size"), list(SIZES), index=1, horizontal=True, key="map_size",
                    format_func=lambda k: t(k, SIZES_EN[k]))
    tab_map, tab_3d, tab_2d = st.tabs([t("互動地圖", "Interactive map"), t("3D 校園導覽", "3D campus tour"),
                                       t("2D 校園道路圖", "2D road map")])

    with tab_map:
        interactive_map(SIZES[size])

    with tab_3d:
        st.link_button(t("↗ 在新分頁開啟 3D 導覽", "↗ Open the 3D tour in a new tab"), MAP_URL)
        st.iframe(MAP_URL, height=SIZES[size])
        st.caption(t("地圖由國立清華大學 3D 校園導覽提供。若視窗內無法載入，請改用「在新分頁開啟」。",
                     "Map by the NTHU 3D campus guide. If it doesn't load here, open it in a new tab."))

    with tab_2d:
        if not ROADS_FILE.exists():
            st.warning(t("找不到 static/maps/campus_roads.jpg", "static/maps/campus_roads.jpg not found"))
        else:
            st.link_button(t("↗ 在新分頁開啟原圖", "↗ Open the full image in a new tab"), ROADS_URL)
            viewer = VIEWER.replace("__SRC__", ROADS_URL)
            if is_en():
                for zh, en in VIEWER_EN.items():
                    viewer = viewer.replace(zh, tr(en))
            st.iframe(viewer, height=SIZES[size])
            st.caption(t("清華校園道路圖：各道路行經的館舍（校園規劃組、駐警隊製，113.12.30 更新底圖）。",
                         "NTHU campus road map: buildings along each road (by Campus Planning and Campus Police, base map updated 2024-12-30)."))


FEATURE = Feature(title="校園地圖", icon="🗺️", render=render, slug="map", ico="map", title_en="Campus Map")
