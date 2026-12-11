"""共用介面元件與全域樣式：所有頁面的美化與動畫都集中在這裡。

設計原則：
- 主題中性：不寫死底色 / 文字色，跟著 Streamlit 的淺色、深色、自動主題走。
- 動畫短而輕（0.2–0.5 秒），只在「出現」時播放；系統開啟「減少動態效果」時全部關閉。
- 同時相容 Streamlit 1.37（Anaconda）與新版（1.5x+）的 DOM 結構。
"""
import html as _html
import json as _json

import streamlit as st

from core import icons

ACCENT = "#6C63FF"

_CSS = """
<style>
:root{
  --acc:#6C63FF; --acc2:#8E7CFF; --acc3:#B39DFF;
  --acc-soft:rgba(108,99,255,.12); --acc-line:rgba(108,99,255,.35);
  --acc-text:color-mix(in srgb,#6C63FF 82%,currentColor); /* 文字用：深色主題自動變亮 */
  --line:rgba(127,127,127,.20); --surface:rgba(127,127,127,.06);
  --ease:cubic-bezier(.22,.8,.24,1); --spring:cubic-bezier(.34,1.56,.64,1);
  --solid:transparent; /* 與頁面底色相同的不透明色（見下方 @supports） */
  --card-bg:linear-gradient(var(--surface),var(--surface)),var(--solid);
}
/* 依文字顏色推回頁面底色：深色文字 → 白底；淺色文字 → Streamlit 深色主題的底色。
   卡片先鋪這層不透明底，背景的極光就不會透進格子裡。舊瀏覽器不支援時維持原本的半透明。 */
@supports (color:hsl(from red h s l)){
  :root{--solid:hsl(from currentColor 220 24 clamp(7,calc((50 - l) * 999),100))}
}

/* ---------- 動態背景（所有分頁）：兩層緩慢漂移的極光色塊 + 一層光點 ----------
   效能：不用 filter:blur（全螢幕模糊每一格都要重算），改用較寬的漸層讓邊緣自然變柔；
   只做 translate3d（交給 GPU 合成，不重畫），手機 / 觸控裝置 / 省電省流量時背景完全靜止。 */
.stApp{isolation:isolate}
.stApp::before,.stApp::after,[data-testid="stAppViewContainer"]::before{
  content:"";position:fixed;pointer-events:none;z-index:-1}
.stApp::before,.stApp::after{inset:-10%;backface-visibility:hidden}
.stApp::before{
  background:radial-gradient(circle at 22% 28%,rgba(108,99,255,.26),transparent 42%),
             radial-gradient(circle at 78% 18%,rgba(229,72,111,.17),transparent 38%),
             radial-gradient(circle at 62% 82%,rgba(46,158,106,.15),transparent 40%);
  animation:auroraA 40s ease-in-out infinite alternate}
.stApp::after{
  background:radial-gradient(circle at 75% 62%,rgba(44,139,201,.19),transparent 38%),
             radial-gradient(circle at 28% 78%,rgba(224,138,30,.13),transparent 36%),
             radial-gradient(circle at 45% 40%,rgba(155,81,224,.12),transparent 38%);
  animation:auroraB 52s ease-in-out infinite alternate}
[data-testid="stAppViewContainer"]::before{inset:0;opacity:.5;
  background-image:radial-gradient(rgba(108,99,255,.35) 1.2px,transparent 1.6px);background-size:34px 34px;
  -webkit-mask-image:radial-gradient(ellipse at 50% 30%,#000 10%,transparent 70%);
          mask-image:radial-gradient(ellipse at 50% 30%,#000 10%,transparent 70%)}
@keyframes auroraA{0%{transform:translate3d(0,0,0)}50%{transform:translate3d(5%,-4%,0)}100%{transform:translate3d(-4%,4%,0)}}
@keyframes auroraB{0%{transform:translate3d(0,0,0)}50%{transform:translate3d(-5%,3%,0)}100%{transform:translate3d(4%,-4%,0)}}
@media (max-width:640px),(pointer:coarse),(prefers-reduced-data:reduce){.stApp::before,.stApp::after{animation:none}}
[data-testid="stHeader"]{background:transparent!important}
/* 右上角選單只留主題切換：隱藏 Print、Record screen（Rerun / Clear cache / Deploy 由 config.toml 的 toolbarMode="viewer" 隱藏） */
[data-testid="stMainMenuItem-print"],[data-testid="stMainMenuItem-recordScreencast"],[data-testid="stMainMenuDivider"]{display:none!important}
/* 平台浮水印：只藏 Fork / GitHub 圖示、頂部彩條、右下角皇冠與開發者頭像徽章 */
[data-testid="stToolbarActions"],[data-testid="stDecoration"],[class*="viewerBadge"],
[data-testid="manage-app-button"],.stAppDeployButton{display:none!important}
/* 頂部列、三點選單（Settings / 深色模式）、本機的 Rerun 狀態列一定要留著可以點 */
[data-testid="stHeader"],[data-testid="stToolbar"],#MainMenu,[data-testid="stMainMenu"],
[data-testid="stStatusWidget"]{visibility:visible!important;pointer-events:auto!important}
/* 寫登入 cookie 用的隱形元件（見 core/auth.py）不佔版面 */
:is([data-testid="stElementContainer"],.element-container):has(iframe[srcdoc*="nthu_assistant_s"]){display:none!important}
/* 一鍵回首頁（見 core/nav.py 的 home_button）：側邊欄裡的真按鈕與安裝用的隱形元件都不顯示 */
.st-key-nthu_home_go,
:is([data-testid="stElementContainer"],.element-container):has(iframe[srcdoc*="nthu_assistant_home"]){display:none!important}
#nthu-home{flex:none;display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box;
  width:34px;height:34px;margin:0 0 0 10px;padding:0;border-radius:10px;cursor:pointer;
  background:#fff;color:#6C63FF;border:1px solid rgba(108,99,255,.22);box-shadow:0 2px 8px rgba(30,20,90,.12);
  transition:transform .18s var(--ease),box-shadow .18s ease,border-color .18s ease}
#nthu-home:first-child{margin-left:1rem}  /* 側邊欄展開時沒有 >>，自己靠左 */
#nthu-home:hover{transform:translateY(-1px);border-color:#6C63FF;box-shadow:0 6px 16px rgba(108,99,255,.25)}
#nthu-home:active{transform:scale(.94)}
#nthu-home:focus-visible{outline:2px solid #6C63FF;outline-offset:2px}
#nthu-home .ico{width:19px;height:19px;vertical-align:0;display:block}  /* 專案原本的首頁 icon（mask，顏色跟著按鈕的紫色） */
#nthu-home{font-size:1.05rem;line-height:1}  /* 沒有圖檔時顯示的 🏠 */
#nthu-home.fixed{position:fixed;top:12px;left:3.6rem;z-index:999991;margin:0}  /* 舊版 Streamlit 找不到頂部列時的備案 */
@media (max-width:430px){#nthu-home{width:32px;height:32px;margin-left:8px}#nthu-home .ico{width:18px;height:18px}}
[data-testid="stExpander"] details{background:var(--solid)}

/* ---------- 動畫 ---------- */
@keyframes fadeUp{from{opacity:0;transform:translate3d(0,8px,0)}to{opacity:1;transform:none}}
@keyframes fadeIn{from{opacity:0}to{opacity:1}}
@keyframes popIn{from{opacity:0;transform:scale(.94)}to{opacity:1;transform:none}}
@keyframes slideRight{from{opacity:0;transform:translateX(-10px)}to{opacity:1;transform:none}}
@keyframes floaty{0%,100%{transform:translate3d(0,0,0)}50%{transform:translate3d(0,-5px,0)}}
@keyframes pulse{0%,100%{box-shadow:0 0 0 0 rgba(229,72,111,.35)}50%{box-shadow:0 0 0 6px rgba(229,72,111,0)}}
@keyframes livePulse{0%,100%{opacity:1}50%{opacity:.35}}
@keyframes barGrow{from{transform:scaleX(0)}to{transform:scaleX(1)}}

/* ---------- 版面 ---------- */
.block-container,[data-testid="stMainBlockContainer"]{padding-top:2.4rem;padding-bottom:3rem;max-width:1100px}
hr{border-color:var(--line)!important}

/* 換頁 / 切換分頁時，內容由下往上淡入 */
.block-container>div>[data-testid="stVerticalBlock"]>[data-testid="stElementContainer"],
.block-container>div>[data-testid="stVerticalBlock"]>[data-testid="element-container"],
.block-container>div>[data-testid="stVerticalBlock"]>[data-testid="stHorizontalBlock"],
.block-container>div>[data-testid="stVerticalBlock"]>div>[data-testid="stHorizontalBlock"],
.block-container>div>[data-testid="stVerticalBlock"]>[data-testid="stExpander"],
.block-container>div>[data-testid="stVerticalBlock"]>[data-testid="stTabs"],
.block-container>div>[data-testid="stVerticalBlock"]>div>[data-testid="stTabs"]{animation:fadeUp .32s var(--ease) both}
[data-testid="stTabPanel"],[data-baseweb="tab-panel"]{animation:fadeUp .28s var(--ease) both}
[data-testid="stExpanderDetails"]{animation:fadeIn .3s ease both}
[data-testid="stAlert"],[data-testid="stAlertContainer"]{animation:slideRight .35s var(--ease) both}

/* ---------- 側邊欄 ---------- */
@media (min-width:992px){
  [data-testid="stSidebar"]:is([aria-expanded="true"],[data-collapsed="false"]){width:340px!important;min-width:340px!important;max-width:340px!important}
  [data-testid="stSidebarNavLink"]{padding:10px 14px!important;margin:2px 0}
  [data-testid="stSidebarNavLink"] span{font-size:1.12rem!important}
  [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,[data-testid="stSidebar"] label p{font-size:1.02rem}
}
/* 手機：Streamlit 開關側邊欄是把寬度從 0 拉到 300px（每一格都要重排整頁 → 卡頓）。
   改成固定寬度、浮在內容上方，只用 transform 滑進滑出（GPU 合成、不重排），寬度也縮小、項目排緊一點 */
@media (max-width:767.98px){
  [data-testid="stSidebar"]{--sbw:min(256px,74vw);position:fixed!important;top:0;left:0;bottom:0;height:100dvh!important;
    width:var(--sbw)!important;min-width:var(--sbw)!important;max-width:var(--sbw)!important;
    transition:transform .26s cubic-bezier(.22,.8,.24,1),box-shadow .26s ease!important;will-change:transform;
    contain:layout paint style;box-shadow:10px 0 30px rgba(0,0,0,.28)}
  [data-testid="stSidebar"][aria-expanded="false"]{transform:translate3d(-105%,0,0)!important;box-shadow:none}
  [data-testid="stSidebarContent"]{overscroll-behavior:contain}
  [data-testid="stSidebarNavLink"]{padding:5px 10px!important;margin:1px 0;min-height:2.3rem}
  [data-testid="stSidebarNavLink"] span{font-size:.95rem!important}
  [data-testid="stSidebarNavItems"] [data-testid="stSidebarNavLink"]::before{width:19px!important;height:19px!important;margin-right:10px!important}
  [data-testid="stSidebarUserContent"] .side-brand{font-size:1.3rem;left:1rem}
  [data-testid="stSidebarUserContent"] :is([data-testid="stElementContainer"],.element-container):has(.side-brand){left:1rem!important}
}
[data-testid="stSidebar"] h1{font-size:1.6rem;font-weight:800;letter-spacing:.5px}
[data-testid="stSidebarNavLink"]{display:flex!important;align-items:center}
/* 1.37 會把導覽清單限高並出現「View more」，全部展開 */
[data-testid="stSidebarNavItems"]{max-height:none!important}
[data-testid="stSidebarNavViewButton"]{display:none!important}
[data-testid="stSidebarNavLink"]{border-radius:10px;transition:background .2s ease,transform .2s var(--ease)}
@media (hover:hover){[data-testid="stSidebarNavLink"]:hover{transform:translateX(3px);background:var(--acc-soft)!important}}
[data-testid="stSidebarNavLink"][aria-current="page"],[data-testid="stSidebarNavLink"].active{background:var(--acc-soft)!important;box-shadow:inset 3px 0 0 var(--acc)}
[data-testid="stSidebarNavLink"] span{transition:color .2s}
[data-testid="stSidebarNavLink"][aria-current="page"] span{color:var(--acc)!important;font-weight:700}

/* ---------- 按鈕 ---------- */
.stButton>button,.stFormSubmitButton>button{border-radius:12px;font-weight:600;transition:transform .18s var(--ease),box-shadow .18s ease,background .18s ease,border-color .18s ease}
@media (hover:hover){.stButton>button:hover,.stFormSubmitButton>button:hover{transform:translateY(-1px);box-shadow:0 6px 16px rgba(108,99,255,.22);border-color:var(--acc);color:var(--acc)}}
.stButton>button:active,.stFormSubmitButton>button:active{transform:translateY(0) scale(.97)}
[data-testid="stBaseButton-primary"],[data-testid="stBaseButton-primaryFormSubmit"],
[data-testid="baseButton-primary"],[data-testid="baseButton-primaryFormSubmit"]{background:linear-gradient(120deg,var(--acc),var(--acc2))!important;border:none!important;color:#fff!important}
[data-testid="stBaseButton-primary"]:hover,[data-testid="stBaseButton-primaryFormSubmit"]:hover,
[data-testid="baseButton-primary"]:hover,[data-testid="baseButton-primaryFormSubmit"]:hover{filter:brightness(1.08);color:#fff!important;box-shadow:0 8px 20px rgba(108,99,255,.35)}
/* 連結按鈕（st.link_button type="primary"）也用主題紫 */
[data-testid="stBaseLinkButton-primary"]{background:linear-gradient(120deg,var(--acc),var(--acc2))!important;border:none!important;color:#fff!important}
[data-testid="stBaseLinkButton-primary"]:hover{filter:brightness(1.08);color:#fff!important;box-shadow:0 8px 20px rgba(108,99,255,.35)}

/* ---------- Streamlit 內建元件改成主題紫（取代預設紅） ---------- */
[data-testid="stTab"]{transition:color .2s}
[data-testid="stTab"][aria-selected="true"],[data-testid="stTab"][aria-selected="true"] p{color:var(--acc)!important}
[data-testid="stTab"][aria-selected="true"]>div:not([data-testid]){background:var(--acc)!important}
[data-baseweb="tab-highlight"]{background-color:var(--acc)!important}
[data-testid="stTab"]:hover p{color:var(--acc)}
[data-testid="stTabs"] [role="tab"]{font-weight:600;font-size:1rem}
[data-baseweb="input"]:focus-within,[data-baseweb="base-input"]:focus-within,[data-baseweb="textarea"]:focus-within,
[data-testid="stTextInputRootElement"]:focus-within,[data-testid="stNumberInputContainer"]:focus-within,
[data-baseweb="select"]>div:focus-within{border-color:var(--acc)!important}
[data-baseweb="tag"],[data-testid="stMultiSelectTagsContainer"] [role="group"]>span{background:var(--acc)!important;animation:popIn .25s var(--spring) both}
label[data-testid="stRadioOption"]:has(input:checked)>div:first-of-type>div:not([data-testid]),
[data-baseweb="radio"]:has(input:checked)>div:first-of-type{background:var(--acc)!important;border-color:var(--acc)!important}
[data-testid="stCheckbox"] label:has(input:checked)>div:first-of-type,
[data-testid="stCheckbox"] label:has(input:checked)>span:first-of-type{background-color:var(--acc)!important;border-color:var(--acc)!important}
[data-testid="stExpander"] details{border-radius:14px;border-color:var(--line);transition:border-color .2s,box-shadow .2s}
[data-testid="stExpander"] details:hover{border-color:var(--acc-line)}
[data-testid="stExpander"] details[open]{box-shadow:0 6px 20px rgba(108,99,255,.08)}
[data-testid="stVerticalBlockBorderWrapper"]:has(>div>[data-testid="stVerticalBlock"]){border-radius:16px}
[data-testid="stMetric"]{background:var(--card-bg);border:1px solid var(--line);border-radius:14px;padding:12px 16px;animation:popIn .4s var(--ease) both}
[data-testid="stMetricValue"]{color:var(--acc-text)}
iframe[title="st.iframe"],[data-testid="stIFrame"]{border-radius:16px;border:1px solid var(--line)!important;
  box-shadow:0 10px 28px rgba(108,99,255,.12);animation:fadeUp .5s var(--ease) both;background:var(--card-bg)}

/* ---------- 頁首 Hero ---------- */
.hero{position:relative;overflow:hidden;display:flex;align-items:center;gap:18px;padding:22px 26px;margin-bottom:8px;border-radius:20px;
  background:linear-gradient(120deg,#6C63FF,#8E7CFF 55%,#B39DFF);animation:fadeUp .35s var(--ease) both;box-shadow:0 10px 28px rgba(108,99,255,.25)}
.hero::before,.hero::after{content:"";position:absolute;border-radius:50%;background:rgba(255,255,255,.13);pointer-events:none}
.hero::before{width:220px;height:220px;right:-60px;top:-110px}
.hero::after{width:120px;height:120px;right:140px;bottom:-80px}
.hero-icon{font-size:2.3rem;line-height:1;background:rgba(255,255,255,.2);border-radius:16px;padding:12px 14px;
  animation:floaty 3s ease-in-out 2;display:grid;place-items:center}
.hero-icon .ico{width:2.6rem;height:2.6rem;color:#fff;vertical-align:0}
.hero h1{margin:0!important;padding:0!important;font-size:1.75rem!important;color:#fff!important;letter-spacing:.5px}
.hero p{margin:4px 0 0!important;opacity:.92;font-size:.95rem;color:#fff!important}

/* ---------- 卡片 ---------- */
.card{background:var(--card-bg);border:1px solid var(--line);border-radius:16px;padding:16px 18px;margin-bottom:14px;
  transition:transform .25s var(--ease),box-shadow .25s ease,border-color .25s ease;animation:fadeUp .35s var(--ease) both}
@media (hover:hover){.card:hover{transform:translateY(-3px);box-shadow:0 12px 28px rgba(108,99,255,.14);border-color:var(--acc-line)}}
:is([data-testid="stColumn"],[data-testid="column"]):nth-child(2) .card{animation-delay:.07s}
:is([data-testid="stColumn"],[data-testid="column"]):nth-child(3) .card{animation-delay:.14s}
:is([data-testid="stColumn"],[data-testid="column"]):nth-child(4) .card{animation-delay:.21s}
.card-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px}
.card-title{font-weight:700;font-size:1.05rem}
.sub{display:flex;justify-content:space-between;align-items:center;margin:12px 0 4px;font-weight:700;font-size:.92rem;color:var(--acc-text)}
.sub .muted{font-weight:400}
.big{font-size:1.5rem;font-weight:800;color:var(--acc-text);line-height:1.3}
.muted{opacity:.62;font-size:.85rem}
.empty{text-align:center;padding:10px 0 4px;opacity:.6;font-size:.9rem}
.empty .em{display:block;width:max-content;margin:0 auto 4px;font-size:1.8rem;animation:floaty 3s ease-in-out 2}
.badge{display:inline-flex;align-items:center;gap:4px;padding:2px 10px;border-radius:999px;font-size:.75rem;font-weight:700;white-space:nowrap;
  color:color-mix(in srgb,var(--c,#6C63FF) 78%,currentColor);background:color-mix(in srgb,var(--c,#6C63FF) 15%,transparent)}
.badge.live::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor;animation:livePulse 1.4s ease-in-out infinite}
.row{display:flex;justify-content:space-between;align-items:center;padding:8px 6px;margin:0 -6px;border-bottom:1px dashed var(--line);gap:8px;border-radius:8px;
  transition:background .2s;animation:slideRight .4s var(--ease) both}
.row:hover{background:var(--acc-soft)}
.row:last-child{border-bottom:none}
.row:nth-child(2){animation-delay:.04s}.row:nth-child(3){animation-delay:.08s}.row:nth-child(4){animation-delay:.12s}
.row:nth-child(5){animation-delay:.16s}.row:nth-child(n+6){animation-delay:.2s}
.row .t{font-weight:700}
.row .e{color:var(--acc-text);font-weight:600;font-size:.9rem;text-align:right}
.row.dim{opacity:.45}
.progress{height:4px;border-radius:4px;background:var(--line);overflow:hidden;margin-top:10px}
.progress>i{display:block;height:100%;background:linear-gradient(90deg,var(--acc),var(--acc3));transform-origin:left;animation:barGrow .8s var(--ease) both}

/* ---------- 考試 ---------- */
.line-dot{display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:8px;vertical-align:middle;flex:none}
.line-dot.sm{width:9px;height:9px;margin-right:6px}
.card.route{border-top-left-radius:14px;border-top-right-radius:14px}
.exam{border-left:5px solid var(--acc)}
.exam.urgent{border-left-color:#E5486F;background:linear-gradient(rgba(229,72,111,.07),rgba(229,72,111,.07)),var(--solid)}
.exam.urgent .badge{animation:pulse 2s ease-in-out 3}
.links{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.link-chip{display:inline-flex;align-items:center;gap:4px;padding:3px 12px;border-radius:999px;font-size:.8rem;font-weight:600;
  text-decoration:none!important;color:var(--acc-text)!important;background:var(--acc-soft);border:1px solid var(--acc-line);
  transition:transform .18s var(--ease),background .18s,box-shadow .18s;animation:popIn .3s var(--ease) both}
@media (hover:hover){.link-chip:hover{transform:translateY(-1px);background:rgba(108,99,255,.2);box-shadow:0 4px 12px rgba(108,99,255,.2)}}

/* ---------- 課表 ---------- */
.tt-wrap{overflow-x:auto;padding-bottom:6px;margin-top:6px}
.ttg{display:grid;gap:4px;min-width:560px;background:var(--solid);border-radius:12px;
  grid-template-columns:62px repeat(var(--tt-days,5),minmax(96px,1fr))}
.ttg>div{box-sizing:border-box;border-radius:10px}
.tt-h{background:var(--acc-soft);padding:8px 4px;text-align:center;font-weight:700;font-size:.9rem}
.tt-h.today{background:var(--acc);color:#fff}
.tt-p{background:var(--surface);text-align:center;padding:4px;font-weight:800;display:flex;flex-direction:column;justify-content:center}
.tt-p small{display:block;opacity:.6;font-size:.62rem;line-height:1.15;font-weight:400}
.tt-e{background:rgba(127,127,127,.04)}
.ttg>.tt-c{justify-self:start;width:100%;padding:6px 8px;font-size:.78rem;line-height:1.35;overflow:hidden;
  animation:popIn .4s var(--ease) both;transition:transform .2s var(--ease),box-shadow .2s;cursor:default}
@media (hover:hover){.ttg>.tt-c:hover{transform:scale(1.03);box-shadow:0 6px 16px rgba(0,0,0,.12);z-index:2}}
.tt-c b{font-size:.86rem}
.ttg>.tt-c>*{display:block}
.tt-x{color:#E5486F;font-weight:600}

/* 手機：整張課表塞進螢幕寬度，不用左右滑。節次欄縮窄，課程方塊縮小字、隱藏老師與「考試 / 作業」字樣 */
@media (max-width:640px){
  .ttg{min-width:0;gap:2px;grid-template-columns:32px repeat(var(--tt-days,5),minmax(0,1fr))}
  .ttg>div{border-radius:6px}
  .tt-h{padding:5px 0;font-size:.72rem}
  .tt-p{padding:2px 0;font-size:.72rem}
  .tt-p small{font-size:.5rem;letter-spacing:-.02em}
  .ttg>.tt-c{padding:3px 3px 3px 4px;font-size:.6rem;line-height:1.25;border-left-width:3px!important;
    overflow-wrap:anywhere;word-break:break-word}
  .ttg>.tt-c:hover{transform:none}
  .tt-c b{font-size:.66rem;line-height:1.2}
  .tt-c .tt-t,.tt-c .tt-k{display:none}
  .tt-c .ico{width:.9em;height:.9em}
}

@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
</style>
"""


def esc(text) -> str:
    """跳脫使用者輸入，避免破壞 HTML 或被當成 LaTeX（$）。"""
    return _html.escape(str(text)).replace("$", "&#36;")


def inject_css(extra: str = "") -> None:
    st.markdown(_CSS + (f"<style>{extra}</style>" if extra else ""), unsafe_allow_html=True)


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def static_page(url: str, height: int) -> None:
    """嵌入站內靜態頁（例如 app/static/maps/xxx.html?v=..#設定）。

    st.iframe 只把 / 開頭的字串當網址，但 Streamlit Cloud 要用相對網址才找得到 static 檔，
    所以先放一個小 srcdoc，再依外層頁面的網址換成真正的頁面（同網域，可以操作外層頁面）。
    """
    js = "location.replace(new URL(%s, parent.document.baseURI).href)" % _json.dumps(url)
    st.iframe(f"<script>{js}</script>", height=height)


def fab_css(key: str, ico: str, level: int = 0, size: int = 52) -> str:
    """右下角浮動圓形按鈕（st.button(key=key)）的 CSS。level 0 在最下面，1 疊在它上方，以此類推。

    size：電腦版按鈕直徑（px），icon 跟著等比例放大；手機上一律縮成 42px。
    按鈕文字藏起來只留 icon（螢幕報讀器仍讀得到）；有彈出視窗或 ⋮ 選單時隱藏；
    手機上縮小、側邊欄展開時也隱藏，避免擋住內容。
    """
    k = f".st-key-{key}"
    ico_px = round(size * 24 / 52)
    css = (f"{k}{{position:fixed!important;right:22px;bottom:calc({22 + level * 64}px + env(safe-area-inset-bottom));"
           f"z-index:999;width:auto!important}}"
           f"{k} button{{width:{size}px;height:{size}px;min-height:0;padding:0;border-radius:50%;border:none;"
           "background:linear-gradient(135deg,#6C63FF,#8B7DFF);color:#fff;box-shadow:0 8px 22px rgba(108,99,255,.38);"
           "transition:transform .2s ease,box-shadow .2s ease}"
           f"{k} button:hover{{transform:translateY(-2px);box-shadow:0 12px 26px rgba(108,99,255,.48);color:#fff}}"
           f"{k} button:active{{transform:scale(.94)}}")
    if icons.has(ico):
        css += (f"{k} button p{{font-size:0;line-height:0}}" + icons.before_css(f"{k} button p", ico, size=f"{ico_px}px")
                + f"{k} button p::before{{margin-right:0}}")
    css += (f"body:has([role='dialog']) {k},body:has([data-testid='stPopoverBody']) {k}{{display:none}}"
            f"@media (max-width:640px){{{k}{{right:14px;bottom:calc({14 + level * 52}px + env(safe-area-inset-bottom))}}"
            f"{k} button{{width:42px;height:42px;opacity:.92}}"
            f"{k} button p::before{{width:19px!important;height:19px!important}}"
            f"body:has([data-testid='stSidebar'][aria-expanded='true']) {k}{{display:none}}}}")
    return css


def fab_tip_css(key: str, text: str, size: int = 52) -> str:
    """浮動按鈕（fab_css）上方的小提示框，例如「新增校外餐廳」。size 要和 fab_css 的 size 一樣（箭頭才會對準按鈕中間）。

    - 用 ::before（提示框）/ ::after（小箭頭）畫在按鈕外框上，跟著按鈕一起出現 / 隱藏；pointer-events:none，不擋點擊。
    - 電腦（有滑鼠的裝置）：每次打開頁面都顯示，滑鼠移到按鈕上再離開後淡出（需要同一頁也呼叫 fab_tip_js）。
    - 手機、平板（沒有 hover）：一直顯示；字更小、離按鈕更近。
    """
    k, off = f".st-key-{key}", f"body.tip-off-{key}"
    text = _json.dumps(text, ensure_ascii=False)  # 當成 CSS 字串，引號會正確跳脫
    pair = f"{k}::before,{k}::after"
    return (f"{k}::before{{content:{text};position:absolute;right:0;bottom:calc(100% + 9px);white-space:nowrap;"
            "background:linear-gradient(135deg,#6C63FF,#8B7DFF);color:#fff;font-size:.78rem;font-weight:600;line-height:1.2;"
            "padding:5px 10px;border-radius:10px;box-shadow:0 4px 12px rgba(108,99,255,.35);pointer-events:none;"
            "animation:fabTipIn .35s ease both}"
            f"{k}::after{{content:'';position:absolute;right:{size // 2 - 5}px;bottom:calc(100% + 4px);width:10px;height:10px;"
            "background:#7C72FF;transform:rotate(45deg);border-radius:2px;pointer-events:none;animation:fabTipIn .35s ease both}"
            "@keyframes fabTipIn{from{opacity:0;translate:0 4px}to{opacity:1;translate:0 0}}"
            "@keyframes fabTipOut{from{opacity:1}to{opacity:0;translate:0 4px}}"
            f"@media (prefers-reduced-motion:reduce){{{pair}{{animation:none}}}}"
            "@media (max-width:640px){"
            f"{k}::before{{font-size:.68rem;padding:3px 7px;border-radius:8px;bottom:calc(100% + 6px)}}"
            f"{k}::after{{width:7px;height:7px;right:17px;bottom:calc(100% + 3px)}}}}"
            "@media (hover:hover) and (pointer:fine){"
            f"{off} {k}::before,{off} {k}::after{{animation:fabTipOut .25s ease forwards}}}}"
            "@media (hover:hover) and (pointer:fine) and (prefers-reduced-motion:reduce){"
            f"{off} {k}::before,{off} {k}::after{{animation:none;opacity:0}}}}")


# 裝到外層頁面執行：滑鼠移到浮動按鈕上、再移開時，在 body 加上 tip-off-<key>（fab_tip_css 讓提示淡出）。
# 用事件委派掛在 document 上（每個按鈕只掛一次），Streamlit 重畫按鈕也不會失效。
# 每次進到該頁（iframe 重新掛上）先拿掉 tip-off-<key>，所以每次打開頁面提示都會再出現。
_FAB_TIP_JS = r"""(function(){
var d=document,key=%(key)s,K='.st-key-'+key,off='tip-off-'+key;d.body.classList.remove(off);
window.__fabTips=window.__fabTips||{};if(window.__fabTips[key]){return;}window.__fabTips[key]=true;
d.addEventListener('mouseout',function(e){
  var f=e.target&&e.target.closest?e.target.closest(K):null;if(!f){return;}
  if(e.relatedTarget&&f.contains(e.relatedTarget)){return;}  /* 還在按鈕範圍內移動，不算離開 */
  d.body.classList.add(off);
});
})();"""


def fab_tip_js(key: str) -> None:
    """配合 fab_tip_css：電腦版滑過按鈕再離開後收起提示。請放在 render() 一開頭（位置固定，重畫時才不會被重新掛上）。"""
    code = _FAB_TIP_JS % {"key": _json.dumps(key)}
    st.iframe(
        f"<script>/* nthu_assistant_sfabtip_{key}：上面的 CSS 依 nthu_assistant_s 把 iframe 藏起來，不佔版面 */"
        "(function(){const doc=window.parent.document;const s=doc.createElement('script');"
        f"s.textContent={_json.dumps(code)};doc.head.appendChild(s);s.remove();}})();</script>",
        height=1)


def hero(title: str, subtitle: str = "", icon: str = "") -> None:
    """icon 可以是自訂 icon 名稱（見 core/icons.py）或 emoji。"""
    icon = icons.icon(icon) if icons.has(icon) else icon
    html(f'<div class="hero"><div class="hero-icon">{icon}</div>'
         f'<div><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div></div>')


def badge(text: str, color: str = ACCENT, live: bool = False, ico: str = "") -> str:
    """膠囊標籤。只需給一個主色，淺色 / 深色主題會自動調整明暗；ico 是前面的自訂 icon 名稱。"""
    cls = "badge live" if live else "badge"
    # 直接寫入顏色（舊版 Streamlit 會濾掉 inline 的 CSS 變數）；color-mix 搭配 currentColor 讓深色主題自動變亮
    style = (f"color:color-mix(in srgb,{color} 78%,currentColor);"
             f"background:color-mix(in srgb,{color} 15%,transparent)")
    prefix = icons.icon(ico) + " " if ico else ""
    return f'<span class="{cls}" style="{style}">{prefix}{esc(text)}</span>'


def card(inner: str, cls: str = "") -> str:
    """回傳卡片 HTML（需用 html() 顯示）。inner 內的使用者文字請先用 esc()。"""
    return f'<div class="card {cls}">{inner}</div>'


def empty(emoji: str, text: str) -> str:
    """卡片內的空狀態。"""
    return f'<div class="empty"><span class="em">{emoji}</span>{esc(text)}</div>'
