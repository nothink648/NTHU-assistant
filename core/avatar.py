"""使用者頭像：存在 data/users/<id>/avatar.png（裁成正方形、縮成 AVATAR_PX），沒有上傳時用名字第一個字。

上傳的圖片一律用 Pillow 重新編碼成 PNG：去掉 EXIF（含 GPS 位置）、也擋掉偽裝成圖片的檔案。
"""
from __future__ import annotations

import base64
import hashlib
import io
from functools import lru_cache

from core.i18n import t
from core.storage import user_folder
from core.ui import esc

AVATAR_FILE = "avatar.png"
AVATAR_PX = 160
MAX_BYTES = 5 * 1024 * 1024
TYPES = ["png", "jpg", "jpeg", "webp", "gif"]
# 沒有頭像時的底色：依帳號 id 固定挑一組，團體成員之間比較好分辨
GRADIENTS = [("#6C63FF", "#B39DFF"), ("#E5486F", "#FF8FA8"), ("#2E9E6A", "#7ED6A8"), ("#2C8BC9", "#7CC4F0"),
             ("#E08A1E", "#F5C26B"), ("#9B51E0", "#C99BF2")]


def _path(uid: str):
    return user_folder(uid) / AVATAR_FILE


def has_avatar(uid: str) -> bool:
    return bool(uid) and _path(uid).exists()


def save_avatar(uid: str, data: bytes) -> tuple[bool, str]:
    from PIL import Image, ImageOps, UnidentifiedImageError  # Streamlit 本身就依賴 Pillow

    if len(data) > MAX_BYTES:
        return False, t("圖片太大了，請選 5 MB 以內的檔案", "That image is too large. Please choose one under 5 MB")
    try:
        img = Image.open(io.BytesIO(data))
        img.seek(0)  # GIF 等動圖只取第一張
        img = ImageOps.exif_transpose(img)  # 手機直拍的照片轉正
        img = ImageOps.fit(img.convert("RGBA"), (AVATAR_PX, AVATAR_PX), Image.LANCZOS)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return False, t("無法讀取這張圖片，請換一張 PNG / JPG", "Couldn't read that image. Please try a PNG or JPG")
    path = _path(uid)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    img.save(tmp, "PNG", optimize=True)
    tmp.replace(path)
    return True, t("頭像已更新", "Profile picture updated")


def remove_avatar(uid: str) -> tuple[bool, str]:
    _path(uid).unlink(missing_ok=True)
    return True, t("已移除頭像", "Profile picture removed")


@lru_cache(maxsize=256)
def _data_uri(path: str, mtime: float) -> str:  # mtime 只當快取鍵：換了頭像就重新讀
    with open(path, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode()


def avatar_src(uid: str) -> str | None:
    """頭像的 data URI；沒有上傳時回傳 None。"""
    path = _path(uid) if uid else None
    if not path or not path.exists():
        return None
    return _data_uri(str(path), path.stat().st_mtime)


def user_colors(uid: str) -> tuple[str, str]:
    """每個帳號固定的一組顏色（頭像底色、團體目標裡的成員代表色都用它）。"""
    return GRADIENTS[int(hashlib.md5((uid or "").encode()).hexdigest(), 16) % len(GRADIENTS)]


def avatar_html(uid: str, name: str, size: int = 36, cls: str = "") -> str:
    """圓形頭像 HTML：有上傳就用圖片，沒有就用名字第一個字 + 固定底色。"""
    style = f"width:{size}px;height:{size}px;font-size:{size * 0.42:.0f}px"
    src = avatar_src(uid)
    if src:
        return (f'<img class="avatar {cls}" src="{src}" alt="{esc(name)}" '
                f'style="{style};border-radius:50%;object-fit:cover;flex:none">')
    a, b = user_colors(uid)
    return (f'<span class="avatar {cls}" style="{style};border-radius:50%;display:inline-grid;place-items:center;'
            f'flex:none;font-weight:800;color:#fff;background:linear-gradient(135deg,{a},{b})">'
            f'{esc((name or "?")[:1].upper())}</span>')
