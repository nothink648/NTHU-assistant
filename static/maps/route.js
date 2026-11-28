// 校園路網的共用程式（campus_map.html 與首頁的「下一堂課」小卡都用）：載入 campus.json 後呼叫 buildGraph(D)。
const WALK = 75, BIKE = 220;  // 公尺 / 分鐘（步行約 4.5 km/h；腳踏車約 13 km/h）
let G = null;
function buildGraph(D) {
  const n = D.graph.n, e = D.graph.e, cnt = n.length / 2, k = Math.cos(24.79 * Math.PI / 180);
  const adj = Array.from({length: cnt}, () => []);
  for (let i = 0; i < e.length; i += 3) {
    const a = e[i], b = e[i + 1], kind = e[i + 2];
    const len = Math.hypot((n[a * 2] - n[b * 2]) * 111320 * k, (n[a * 2 + 1] - n[b * 2 + 1]) * 110570);
    adj[a].push([b, len, kind]); adj[b].push([a, len, kind]);
  }
  G = {n, adj, cnt, k};
}
function meters(a, b) { return Math.hypot((a[0] - b[0]) * 111320 * G.k, (a[1] - b[1]) * 110570); }
function node(i) { return [G.n[i * 2], G.n[i * 2 + 1]]; }
function nearest(pt) {
  let best = -1, bd = 1e18;
  for (let i = 0; i < G.cnt; i++) { if (!G.adj[i].length) continue; const d = meters(pt, node(i)); if (d < bd) { bd = d; best = i; } }
  return [best, bd];
}
function route(sources, targets, mode) {
  // sources：[[節點, 起始公尺]]；回傳 {len, cost, path}
  const cost = new Float64Array(G.cnt).fill(Infinity), len = new Float64Array(G.cnt), prev = new Int32Array(G.cnt).fill(-1);
  const heap = [];
  const push = (c, v) => { heap.push([c, v]); let i = heap.length - 1; while (i) { const p = (i - 1) >> 1; if (heap[p][0] <= heap[i][0]) break; [heap[p], heap[i]] = [heap[i], heap[p]]; i = p; } };
  const pop = () => { const top = heap[0], last = heap.pop(); if (heap.length) { heap[0] = last; let i = 0; for (;;) { const l = 2 * i + 1, r = l + 1; let m = i; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === i) break; [heap[m], heap[i]] = [heap[i], heap[m]]; i = m; } } return top; };
  for (const [s, d] of sources) { if (d < cost[s]) { cost[s] = d; len[s] = d; push(d, s); } }
  const tg = new Set(targets);
  while (heap.length) {
    const [c, v] = pop();
    if (c > cost[v]) continue;
    if (tg.has(v)) {
      const path = []; for (let x = v; x !== -1; x = prev[x]) path.push(node(x));
      return {len: len[v], cost: c, path: path.reverse()};
    }
    for (const [w, l, kind] of G.adj[v]) {
      if (mode === "bike" && kind === 1) continue;  // 腳踏車不走樓梯
      const nc = c + l * (mode === "walk" && kind === 1 ? 1.6 : 1);  // 樓梯比較慢
      if (nc < cost[w]) { cost[w] = nc; len[w] = len[v] + l; prev[w] = v; push(nc, w); }
    }
  }
  return null;
}

