"""🎉 完成任務時右下角的「拍手貓」慶祝效果（動畫 + 音效，幾秒後自動淡出消失）。

做法和 core/nav.py 的小房子按鈕一樣：用一個高度 1、被 core/ui.py 藏起來的 iframe（srcdoc 含
「nthu_assistant_s」標記），把一段程式注入外層頁面執行。放在外層頁面（不是 iframe 裡）才不會
因為 Streamlit 重畫而被拆掉，貓也才蓋得到整個畫面右下角。

用法：在某個操作成功後呼叫 celebrate()（見 features/groups.py 打勾完成小目標時）。
"""
from __future__ import annotations

import json

import streamlit as st

GIF_URL = "app/static/celebrate/cat-clapping.gif"  # 相對網址（開頭不加 /，Streamlit Cloud 才找得到）
SND_URL = "app/static/celebrate/cat-clapping.mp3"
SEQ_KEY = "_cheer_seq"  # 每次慶祝遞增，讓 iframe 的 srcdoc 每次都不同、確實重新執行
PENDING = "_cheer_pending"  # 操作成功時設為 True，render() 畫完後觸發一次
SETTINGS_FILE = "settings.json"  # 個人設定（和 core/i18n.py 的語言存在同一個檔）
SETTING_KEY = "cheer"  # settings.json 裡的開關；沒設定時預設關閉
STATE_KEY = "cheer_enabled"  # session 內的開關狀態（避免每次重畫都讀檔）

# 注入外層頁面的程式：document 就是外層頁面。去背的貓直接浮在右下角，配一句稱讚；
# 彈入 → 完整播完整段動畫（約 6.9 秒）→ 淡出後自己移除。
# gif 網址每次都加上獨一無二的參數（?c=時間）：強迫瀏覽器重新載入，確保每次都「從第一格」開始播。
# 音效盡量播，被瀏覽器擋掉也沒關係（動畫照樣出現）。
DURATION_MS = 6900  # 一次完整動畫的長度（fps=18、124 格 ≈ 6.9 秒）

_JS = r"""(function(){
var base=document.baseURI;
var gif=new URL(%(gif)s,base).href, snd=new URL(%(snd)s,base).href, msg=%(msg)s, dur=%(dur)d;
var id='nthu-cheer';
var old=document.getElementById(id); if(old) old.remove();
var box=document.createElement('div'); box.id=id;
box.style.cssText='position:fixed;right:22px;bottom:88px;z-index:2147483646;pointer-events:none;'+
  'display:flex;flex-direction:column;align-items:flex-end;gap:6px';
var bubble=document.createElement('div');
bubble.textContent=msg;
bubble.style.cssText='background:#fff;color:#2b2550;font-weight:800;font-size:15px;padding:7px 15px;'+
  'border-radius:16px 16px 16px 4px;white-space:nowrap;box-shadow:0 6px 18px rgba(0,0,0,.25);'+
  'font-family:"Source Sans Pro",system-ui,"Microsoft JhengHei",sans-serif';
var img=document.createElement('img');
img.alt=''; img.src=gif+(gif.indexOf('?')<0?'?':'&')+'c='+Date.now();  // 唯一網址 → 從第一格重新開始
img.style.cssText='width:160px;height:auto;display:block;filter:drop-shadow(0 10px 20px rgba(0,0,0,.45))';
box.appendChild(bubble); box.appendChild(img);
document.body.appendChild(box);
box.animate([{transform:'translateY(60px) scale(.6)',opacity:0},
             {transform:'translateY(0) scale(1)',opacity:1}],
            {duration:480,easing:'cubic-bezier(.2,1.35,.4,1)'});
try{var a=new Audio(snd); a.volume=0.7; var p=a.play(); if(p&&p.catch)p.catch(function(){});}catch(e){}
setTimeout(function(){
  var f=box.animate([{opacity:1,transform:'translateY(0) scale(1)'},
                     {opacity:0,transform:'translateY(20px) scale(.92)'}],
                    {duration:500,easing:'ease-in',fill:'forwards'});
  f.onfinish=function(){box.remove();};
}, dur);
})();"""


def enabled() -> bool:
    """使用者有沒有開啟「特殊任務完成獎勵」（預設關）。第一次讀個人設定，之後存在 session。"""
    ss = st.session_state
    if STATE_KEY not in ss:
        on = False
        if ss.get("auth_uid"):
            from core.storage import load_user_json
            data = load_user_json(SETTINGS_FILE, {})
            if isinstance(data, dict) and SETTING_KEY in data:
                on = bool(data[SETTING_KEY])
        ss[STATE_KEY] = on
    return ss[STATE_KEY]


def _save(on: bool) -> None:
    if not st.session_state.get("auth_uid"):
        return
    from core.storage import load_user_json, save_user_json
    data = load_user_json(SETTINGS_FILE, {})
    data = data if isinstance(data, dict) else {}
    data[SETTING_KEY] = bool(on)
    save_user_json(SETTINGS_FILE, data)


def _on_toggle(widget_key: str) -> None:
    on = bool(st.session_state.get(widget_key))
    st.session_state[STATE_KEY] = on
    _save(on)


def toggle(key: str = "grp_cheer_toggle") -> None:
    """「特殊任務完成獎勵」開關：關掉後完成小目標就不會出現拍手貓。"""
    from core.i18n import t
    st.toggle(t("特殊任務完成獎勵", "Task completion reward"), value=enabled(), key=key,
              on_change=_on_toggle, args=(key,),
              help=t("完成小目標時，右下角出現拍手貓的慶祝動畫",
                     "Show the clapping-cat celebration when you finish a task"))


def ask(message_zh: str = "太棒了！", message_en: str = "Nice work!") -> None:
    """標記「等一下要慶祝」。在按鈕 / 勾選框的 callback 裡呼叫，畫面重畫後由 play() 真正播放。"""
    if not enabled():  # 使用者關掉了就不慶祝
        return
    from core.i18n import t
    st.session_state[PENDING] = t(message_zh, message_en)


def play() -> None:
    """若有待播的慶祝，就在右下角放一次拍手貓。每次 render() 結尾呼叫一次。"""
    msg = st.session_state.pop(PENDING, None)
    if not msg:
        return
    st.session_state[SEQ_KEY] = seq = st.session_state.get(SEQ_KEY, 0) + 1
    code = _JS % {"gif": json.dumps(GIF_URL), "snd": json.dumps(SND_URL), "msg": json.dumps(msg), "dur": DURATION_MS}
    st.iframe(
        f"<script>/* nthu_assistant_scheer{seq}：core/ui.py 依這個字串把 iframe 藏起來，不佔版面 */"
        "(function(){const doc=window.parent.document;const s=doc.createElement('script');"
        f"s.textContent={json.dumps(code)};doc.head.appendChild(s);s.remove();}})();</script>",
        height=1)
