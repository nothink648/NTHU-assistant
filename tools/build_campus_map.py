"""產生校園互動地圖的資料檔 static/maps/campus.json（大樓外形、高度、分類 + 步行路網）。

資料來源：OpenStreetMap（© OpenStreetMap contributors，ODbL）。地圖或路網有更新時重新執行一次即可：

    python tools/build_campus_map.py            # 從 Overpass API 下載（會快取在 tools/.osm_cache/）
    python tools/build_campus_map.py --offline  # 只用快取

輸出內容：
- buildings：範圍內所有建築（外形、高度）；清華校內有名稱的才可點選、有分類顏色。
- graph：步行路網（節點座標 + 線段），網頁端用 Dijkstra 算最短路線與時間。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "maps" / "campus.json"
CACHE = Path(__file__).resolve().parent / ".osm_cache"
BBOX = (24.7845, 120.9840, 24.8000, 121.0000)  # 南, 西, 北, 東（清華校本部 + 周邊）
NTHU_REL, NYCU_REL = 3605515, 3605537
OVERPASS = "https://overpass-api.de/api/interpreter"
QUERIES = {
    "ways": '[out:json][timeout:90];(way["building"]({b});way["highway"]({b}););out tags geom;',
    "relations": '[out:json][timeout:90];(relation(id:{nthu},{nycu});relation["building"]({b}););out geom;',
}

# 名稱修正：OSM 名稱 → (顯示中文, 英文)。課表教室代碼對照在 features/campus_map.py 的 ROOM_ALIASES。
RENAME = {
    "總圖書館": ("旺宏館（總圖書館）", "Macronix Building (Main Library)"),
    "劉炯朗館": ("劉炯朗館（資電館）", "C.L. Liu Building (EECS)"),
    "第一綜合大樓: 行政大樓": ("第一綜合大樓（行政大樓）", "General Building I (Administration)"),
    "材料科技館: 工程四館": ("材料科技館（工程四館）", "Materials Science and Technology Building"),
    "人文社會館": ("人文社會學院", "Humanities and Social Sciences Building"),
    "國立清華大學創新育成中心": ("創新育成中心", "Innovation Incubation Center"),
    "竹師教育學院大樓": ("竹師教育學院大樓", "College of Education Building"),
    "清華實驗室": ("清華實驗室", "Tsing Hua Lab"),
    "台積館": ("台積館", "TSMC Building"),
    "蒙民偉樓": ("蒙民偉樓", "Mong Man-Wai Building"),
    "儒齋": ("儒齋", "Dormitory Ru"),
    "清華會館": ("清華會館", "Tsing Hua Guest House"),
    "生命科學一館": ("生命科學一館", "Life Science Building I"),
    "生命科學二館": ("生命科學二館", "Life Science Building II"),
    "小吃部": ("小吃部", "Food Court"),
    "風雲樓": ("風雲樓", "Fengyun Building"),
    "水木生活中心": ("水木生活中心", "Shuimu Student Center"),
}
SKIP = {"北校區實驗室廢水處理廠", "南校區實驗室廢水處理廠", "清華大學配水池", "女廁所", "立體機車停車場 (機車塔)", "電工房"}

CATS = [  # (分類, 規則)；由上往下比對中文名稱
    ("food", r"小吃部|風雲樓|水木生活中心|餐廳"),
    ("lib", r"圖書|旺宏|學習資源"),
    ("sport", r"體育|球|游泳|網球|司令台"),
    ("dorm", r"齋|舍|宿舍|山莊"),
    ("admin", r"行政|醫輔|會館|招待|社團|禮堂|演藝廳|駐衛警|名人堂|育成|藝術工坊|陶藝"),
]


def fetch(name: str, offline: bool) -> dict:
    path = CACHE / f"{name}.json"
    if offline or path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    q = QUERIES[name].format(b=",".join(map(str, BBOX)), nthu=NTHU_REL, nycu=NYCU_REL)
    body = urllib.parse.urlencode({"data": q}).encode()
    for i in range(6):
        try:
            req = urllib.request.Request(OVERPASS, data=body, headers={"User-Agent": "campus-map-builder/1.0"})
            with urllib.request.urlopen(req, timeout=150) as r:
                text = r.read().decode("utf-8")
            data = json.loads(text)
            CACHE.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
            return data
        except (OSError, ValueError) as e:  # Overpass 忙碌時會回 HTML 錯誤頁
            print(f"{name}: retry {i + 1} ({e})", file=sys.stderr)
            time.sleep(15 * (i + 1))
    raise SystemExit(f"Overpass 下載失敗：{name}")


# ---------- 幾何 ----------
def ring_from_ways(ways: list[list[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """把多條 outer way 頭尾相接成封閉環。"""
    ways = [w[:] for w in ways if len(w) > 1]
    rings = []
    while ways:
        ring = ways.pop(0)
        while ring[0] != ring[-1]:
            for i, w in enumerate(ways):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[::-1][1:]
                elif w[-1] == ring[0]:
                    ring = w[:-1] + ring
                elif w[0] == ring[0]:
                    ring = w[::-1][:-1] + ring
                else:
                    continue
                ways.pop(i)
                break
            else:
                break  # 接不起來就放棄這一段
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(ring)
    return rings


def inside(pt: tuple[float, float], rings: list) -> bool:
    x, y = pt
    hit = False
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                hit = not hit
    return hit


def centroid(ring: list) -> tuple[float, float]:
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        f = x1 * y2 - x2 * y1
        a += f
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    if abs(a) < 1e-14:
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    return cx / (3 * a), cy / (3 * a)


def meters(a: tuple[float, float], b: tuple[float, float]) -> float:
    k = math.cos(math.radians(24.79))
    return math.hypot((a[0] - b[0]) * 111320 * k, (a[1] - b[1]) * 110570)


def seg_dist(p, a, b) -> float:
    k = math.cos(math.radians(24.79))
    px, py, ax, ay, bx, by = p[0] * k, p[1], a[0] * k, a[1], b[0] * k, b[1]
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy) * 110900


def pts(geom: list[dict]) -> list[tuple[float, float]]:
    return [(round(g["lon"], 6), round(g["lat"], 6)) for g in geom]


# ---------- 主程式 ----------
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()
    ways = fetch("ways", args.offline)["elements"]
    rels = fetch("relations", args.offline)["elements"]

    def outer_rings(rel):
        return ring_from_ways([pts(m["geometry"]) for m in rel["members"]
                               if m["type"] == "way" and m["role"] in ("outer", "") and m.get("geometry")])

    nthu = outer_rings(next(r for r in rels if r["id"] == NTHU_REL))
    nycu = outer_rings(next(r for r in rels if r["id"] == NYCU_REL))

    shapes = []  # (osm id, tags, outer ring)
    for w in ways:
        if "building" in w["tags"] and len(w["geometry"]) >= 4:
            ring = pts(w["geometry"])
            if ring[0] == ring[-1]:
                shapes.append((f"w{w['id']}", w["tags"], ring))
    for r in rels:
        if "building" in r["tags"]:
            rings = outer_rings(r)
            if rings:
                shapes.append((f"r{r['id']}", r["tags"], max(rings, key=len)))

    # ---- 步行路網 ----
    node_id: dict[tuple, int] = {}
    nodes: list[tuple[float, float]] = []
    edges: dict[tuple[int, int], int] = {}  # (a, b) → kind：0 一般、1 樓梯、2 車道
    for w in ways:
        hw = w["tags"].get("highway")
        if not hw or hw in ("proposed", "construction", "motorway", "trunk", "bus_stop", "platform", "elevator"):
            continue
        if w["tags"].get("foot") == "no" or w["tags"].get("access") == "private":
            continue
        kind = 1 if hw == "steps" else 2 if hw in ("secondary", "tertiary", "tertiary_link", "primary") else 0
        line = pts(w["geometry"])
        for a, b in zip(line, line[1:]):
            ia = node_id.setdefault(a, len(node_id))
            ib = node_id.setdefault(b, len(node_id))
            if ia != ib:
                edges[(min(ia, ib), max(ia, ib))] = kind
    nodes = [None] * len(node_id)
    for p, i in node_id.items():
        nodes[i] = p
    # 只留最大的連通區塊（室內走廊、孤立小路連不到外面）
    adj = defaultdict(list)
    for a, b in edges:
        adj[a].append(b)
        adj[b].append(a)
    seen, best = set(), set()
    for s in adj:
        if s in seen:
            continue
        comp, stack = {s}, [s]
        while stack:
            for v in adj[stack.pop()]:
                if v not in comp:
                    comp.add(v)
                    stack.append(v)
        seen |= comp
        if len(comp) > len(best):
            best = comp
    keep = sorted(best)
    remap = {old: new for new, old in enumerate(keep)}
    g_nodes = [nodes[i] for i in keep]
    g_edges = [(remap[a], remap[b], k) for (a, b), k in edges.items() if a in remap and b in remap]

    def doors(ring) -> list[int]:
        """離大樓外牆最近的 3 個路網節點（不同方向的出入口）。"""
        cand = []
        for i, p in enumerate(g_nodes):
            if abs(p[0] - ring[0][0]) > .003 or abs(p[1] - ring[0][1]) > .003:
                continue
            d = 0 if inside(p, [ring]) else min(seg_dist(p, a, b) for a, b in zip(ring, ring[1:]))
            cand.append((d, i))
        cand.sort()
        out = []
        for d, i in cand:
            if d > 60:
                break
            if all(meters(g_nodes[i], g_nodes[j]) > 25 for j in out):
                out.append(i)
            if len(out) == 3:
                break
        return out or [cand[0][1]] if cand else []

    # ---- 大樓 ----
    features, places = [], []
    for oid, tags, ring in shapes:
        c = centroid(ring)
        name = (tags.get("name") or "").strip()
        ours = inside(c, nthu) and not inside(c, nycu)
        lv = tags.get("building:levels")
        try:
            levels = float(lv) if lv else None
        except ValueError:
            levels = None
        btype = tags.get("building", "")
        if levels is None:
            levels = 4 if btype in ("university", "dormitory") else 2
        height = float(tags["height"]) if re.fullmatch(r"\d+(\.\d+)?", tags.get("height", "")) else levels * 3.6
        props = {"h": round(min(height, 80), 1)}
        if ours and name and name not in SKIP:
            zh, en = RENAME.get(name, (name, tags.get("name:en") or ""))
            cat = next((k for k, rx in CATS if re.search(rx, zh)), "teach" if btype in ("university", "school") else "other")
            pid = f"p{len(places)}"
            props.update(id=pid, c=cat)
            places.append({"id": pid, "zh": zh, "en": en, "cat": cat, "lv": int(levels),
                           "c": [round(c[0], 6), round(c[1], 6)], "doors": doors(ring)})
        elif ours:
            props["c"] = "nthu"
        features.append({"type": "Feature", "properties": props,
                         "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in ring]]}})

    # 同名（例如游泳池、小吃部兩棟）：第二棟起加上編號，避免選單裡分不出來
    count = defaultdict(int)
    for p in places:
        count[p["zh"]] += 1
        n = count[p["zh"]]
        if n > 1:
            p["zh"] += f" {n}"
            p["en"] = f"{p['en']} {n}" if p["en"] else ""

    out = {
        "attribution": "© OpenStreetMap contributors (ODbL)",
        "bounds": [BBOX[1], BBOX[0], BBOX[3], BBOX[2]],
        "campus": [[list(p) for p in r] for r in nthu],
        "places": places,
        "buildings": {"type": "FeatureCollection", "features": features},
        "graph": {"n": [c for p in g_nodes for c in p], "e": [v for e in g_edges for v in e]},
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"places {len(places)}  buildings {len(features)}  nodes {len(g_nodes)}  edges {len(g_edges)}  "
          f"{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
