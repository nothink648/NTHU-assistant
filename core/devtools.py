"""🛠 開發者測試工具：按 Alt+Shift+T 打開「調整目前時間」視窗（也可以點左下角的測試時間標籤）。

- 只在開發環境啟用：網址是 localhost / 127.0.0.1，或環境變數 NTHU_DEV=1，或 secrets.toml 的 dev_tools = true。
  正式站（Streamlit Cloud）的一般使用者沒有這個功能。
- 調整的是「這個瀏覽器分頁」的 session：st.session_state["dev_time_offset"]（秒），重新整理頁面就恢復真實時間。
- config.now_tw() 會加上這個偏移，所以全站（課表、公車、餐廳營業、首頁的下一堂課小卡…）都跟著變；
  嵌入的 iframe（互動地圖、下一堂課小卡）由設定裡的 skew 毫秒數校正瀏覽器時鐘。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta

import streamlit as st
import streamlit.components.v1 as components

from config import DEV_OFFSET_KEY, now_tw, time_offset
from core.i18n import fmt_day, t

SHORTCUT = "Alt+Shift+T"

# 裝到外層頁面：快捷鍵與「點測試時間標籤」都去按側邊欄裡藏起來的按鈕（key=nthu_dev_time），只裝一次
_JS = r"""(function(){
if(window.__nthuDev){return;}window.__nthuDev=1;var d=document;
function go(){var b=d.querySelector('.st-key-nthu_dev_time button');if(b){b.click();}}
d.addEventListener('keydown',function(e){
  if(e.altKey&&e.shiftKey&&!e.ctrlKey&&!e.metaKey&&e.code==='KeyT'){e.preventDefault();e.stopPropagation();go();}},true);
d.addEventListener('click',function(e){if(e.target.closest&&e.target.closest('.dev-clock')){go();}});
})();"""

CSS = """<style>
.st-key-nthu_dev_time{display:none!important}
:is([data-testid="stElementContainer"],.element-container):has(.dev-clock){position:absolute!important;width:0!important;height:0!important;margin:0!important}
.dev-clock{position:fixed;left:50%;top:12px;transform:translateX(-50%);z-index:1000010;white-space:nowrap;padding:6px 12px;border-radius:99px;cursor:pointer;
  font-size:.8rem;font-weight:700;color:#fff;background:#E5484D;box-shadow:0 6px 18px rgba(229,72,77,.35);user-select:none}
.dev-clock small{font-weight:500;opacity:.85;margin-left:6px}
</style>"""


def dev_enabled() -> bool:
    if os.environ.get("NTHU_DEV") == "1":
        return True
    try:
        if st.secrets.get("dev_tools"):
            return True
    except Exception:  # 沒有 secrets.toml
        pass
    host = (st.context.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
    return host in ("localhost", "127.0.0.1", "::1")


def skew_ms() -> int:
    """給 iframe 用：測試時間比真實時間快多少毫秒（沒調整時是 0）。"""
    return int(time_offset() * 1000)


def _set(target: datetime | None) -> None:
    ss = st.session_state
    if target is None:
        ss.pop(DEV_OFFSET_KEY, None)
    else:
        real = now_tw() - timedelta(seconds=time_offset())
        ss[DEV_OFFSET_KEY] = (target - real).total_seconds()
    st.rerun()


def _dialog() -> None:
    now = now_tw()
    real = now - timedelta(seconds=time_offset())
    st.caption(t(f"真實時間：{fmt_day(real)} {real:%H:%M}　·　只影響這個分頁，重新整理就恢復",
                 f"Real time: {fmt_day(real)} {real:%H:%M} · Only this tab; reloading resets it"))
    c1, c2 = st.columns(2)
    d = c1.date_input(t("日期", "Date"), now.date(), key="dev_d")
    tm = c2.time_input(t("時間", "Time"), now.time().replace(second=0, microsecond=0), step=300, key="dev_t")
    if st.button(t("套用", "Apply"), type="primary", width="stretch"):
        _set(datetime.combine(d, tm))
    st.caption(t("快速調整", "Quick adjust"))
    steps = [("−1h", -60), ("−10m", -10), ("+10m", 10), ("+1h", 60), ("+1d", 1440)]
    for col, (label, m) in zip(st.columns(len(steps)), steps):
        if col.button(label, key=f"dev_q{m}", width="stretch"):
            _set(now + timedelta(minutes=m))
    if st.button(t("恢復真實時間", "Back to real time"), width="stretch", disabled=not time_offset()):
        _set(None)


def dev_tools() -> None:
    """每次執行都呼叫（app.py，在 st.navigation 之後）。非開發環境什麼都不做。"""
    if not dev_enabled():
        st.session_state.pop(DEV_OFFSET_KEY, None)
        return
    with st.sidebar:
        if st.button(t("調整目前時間", "Set current time"), key="nthu_dev_time"):
            st.dialog(t(f"🛠 測試用：調整目前時間（{SHORTCUT}）", f"🛠 Testing: set current time ({SHORTCUT})"))(_dialog)()
        components.html(
            "<script>/* nthu_assistant_sdev：core/ui.py 依這個字串把 iframe 藏起來 */"
            "(function(){const doc=window.parent.document;const s=doc.createElement('script');"
            f"s.textContent={json.dumps(_JS)};doc.head.appendChild(s);s.remove();}})();</script>",
            height=0)
    st.markdown(CSS.replace("\n", ""), unsafe_allow_html=True)
    if time_offset():
        now = now_tw()
        st.markdown(f'<div class="dev-clock" title="{SHORTCUT}">🛠 {t("測試時間", "Test time")} {fmt_day(now)} {now:%H:%M}'
                    f'<small>{SHORTCUT}</small></div>', unsafe_allow_html=True)
