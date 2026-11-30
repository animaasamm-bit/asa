"""Shared settings, screen rendering and access control used by main.py and admin.py."""
from __future__ import annotations

import html
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup,
                           InputMediaPhoto, Message)
from dotenv import load_dotenv

import texts as T
from db import Database
from emoji import EMO, PLAIN

load_dotenv()
log = logging.getLogger("asa_catalog")
BASE_DIR = Path(__file__).resolve().parent

# ---- settings (environment variables) ------------------------------------
TOKEN = os.getenv("BOT_TOKEN", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")
CHANNEL_ID = os.getenv("CHANNEL_ID", "@Animationbyasa")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/Animationbyasa")
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
CONTACT_URL = os.getenv("CONTACT_URL", "https://t.me/Vivan_Saikyo").strip()
WELCOME_IMAGE = os.getenv("WELCOME_IMAGE", "file_00000000fce88207828570e564df940b.png").strip()
EMOJI_SET = os.getenv("EMOJI_SET", "tgmacicons")
USE_CUSTOM_EMOJI = os.getenv("USE_CUSTOM_EMOJI", "true").strip().lower() not in {"0", "false", "no", "off"}
EMOJI_MAP = os.getenv("EMOJI_MAP", "")
BACKUP_DIR = Path(os.getenv("BACKUP_DIR", "/app/data/backups"))
BACKUP_RETENTION = max(1, int(os.getenv("BACKUP_RETENTION", "7")))
PAGE_SIZE = 6
MEMBER_CACHE_SECONDS = 300
AVAILABILITY_CODES = ("free", "basic", "premium", "vip", "vvip", "updating")


class App:
    """Holds the objects created at startup (database and bot)."""
    db: Database
    bot: Bot


app = App()


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


def esc(value: str | None) -> str:
    return html.escape(value or "", quote=False)


# ---- buttons -------------------------------------------------------------
@dataclass(frozen=True)
class B:
    """One button. role picks the icon (see emoji.py); use role="" for no icon."""
    role: str
    label: str
    data: str | None = None
    url: str | None = None
    style: str | None = None  # "primary" (blue) | "success" (green) | "danger" (red); needs Bot API 9.4


def render(rows: list[list[B]], plain: bool = False) -> InlineKeyboardMarkup:
    keyboard = []
    for row in rows:
        line = []
        for b in row:
            target = {"url": b.url} if b.url else {"callback_data": b.data or "noop"}
            icon = None if (plain or not b.role) else EMO.icon(b.role)
            if b.style and not plain:
                target = {**target, "style": b.style}
            if icon:
                line.append(InlineKeyboardButton(text=b.label, icon_custom_emoji_id=icon, **target))
            else:
                prefix = EMO.plain(b.role) if b.role else ""
                line.append(InlineKeyboardButton(text=f"{prefix} {b.label}".strip(), **target))
        keyboard.append(line)
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def home_rows(admin: bool) -> list[list[B]]:
    rows = [[B("catalog", T.BTN_CATALOG, "catalog:0", style="primary")],
            [B("new", T.BTN_NEW, "new:0"), B("star", T.BTN_FAV, "fav:0")],
            [B("search", T.BTN_SEARCH, "search"), B("packages", T.BTN_PACKAGES, "packages")],
            [B("account", T.BTN_ACCOUNT, "account")]]
    if admin:
        rows.append([B("admin", "Admin panel", "admin")])
    return rows


def home_only() -> list[list[B]]:
    return [[B("home", T.BTN_HOME, "home")]]


def _col(row, key, default=None):
    try:
        value = row[key]
    except (KeyError, IndexError):
        return default
    return default if value is None else value


def back_cb(origin: str, page: int) -> str:
    """Where the Back button of a series card leads, depending on where the user came from."""
    if origin == "s":
        return f"found:{page}"
    if origin == "n":
        return f"new:{page}"
    if origin == "f":
        return f"fav:{page}"
    if origin == "r":
        return "recent"
    if origin == "x":
        return f"cf:free:{page}"
    if origin == "y":
        return f"cf:paid:{page}"
    if origin.startswith("p") and len(origin) > 1:
        return f"pkg:{origin[1:]}:{page}"
    return f"catalog:{page}"


def series_button(r, origin: str, page: int) -> B:
    avail, allp, free = r["availability"], bool(_col(r, "all_packages", False)), int(_col(r, "free_count", 0))
    role = "new" if _col(r, "is_new", False) else T.series_icon_role(avail, allp, free)
    return B(role, f"{r['title']} · {T.series_tag(avail, allp, free)}", f"series:{r['id']}:{origin}:{page}")


def catalog_rows(items, page: int, total: int, prefix: str, origin: str, extra: list[list[B]] | None = None) -> list[list[B]]:
    """prefix: callback name used for paging ('catalog', 'found', 'new', 'fav', 'pkg:vip' ...); origin: where Back returns to."""
    rows = [[series_button(r, origin, page)] for r in items]
    pages = max(1, -(-total // PAGE_SIZE))
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(B("prev", T.BTN_PREV, f"{prefix}:{page - 1}"))
        nav.append(B("", f"{page + 1}/{pages}", "noop"))
        if page + 1 < pages:
            nav.append(B("next", T.BTN_NEXT, f"{prefix}:{page + 1}"))
        rows.append(nav)
    rows.extend(extra or [])
    rows.append([B("home", T.BTN_HOME, "home")])
    return rows


def free_seasons_of(row, seasons) -> list:
    """Seasons users can watch for free: all of them if the series itself is FREE, otherwise those marked free."""
    if row["availability"] == "free":
        return list(seasons)
    return [s for s in seasons if _col(s, "access", "paid") == "free"]


TIER_RANK = {"basic": 1, "premium": 2, "vip": 3, "vvip": 4}


def owns_series(row, entitlements, explicit_codes: set[str]) -> bool:
    """Does a member's access cover this series?

    - entitlement type "series": key is the series id (or exact title)
    - entitlement type "package" (also "membership"/"tier"): key is BASIC/PREMIUM/VIP/VVIP. It covers the series when the
      series is included in all packages, was picked for that package, or (PREMIUM and above, not BASIC) when the package
      level reaches the series level. New seasons belong to the series, so owners get them automatically.
    """
    for e in entitlements:
        kind = str(e["entitlement_type"]).lower()
        key = str(e["entitlement_key"]).strip()
        if kind == "series" and (key == str(row["id"]) or key.lower() == str(row["title"]).lower()):
            return True
        if kind in ("package", "membership", "tier"):
            code = key.lower()
            if _col(row, "all_packages", False) or code in explicit_codes:
                return True
            if code == "vvip" and row["availability"] != "free":   # VVIP: every paid series, including future ones
                return True
            if code != "basic" and code in TIER_RANK and row["availability"] in TIER_RANK \
                    and TIER_RANK[code] >= TIER_RANK[row["availability"]]:
                return True
    return False


def series_rows(sid: int, origin: str, page: int, admin: bool, watch_seasons: list, owned: bool,
                is_fav: bool, can_buy: bool = False, has_channel: bool = False) -> list[list[B]]:
    rows: list[list[B]] = []
    if can_buy:
        rows.append([B("buy", T.BTN_BUY, f"buy:o:{sid}:{origin}:{page}", style="primary")])
    if owned and has_channel:
        rows.append([B("lock", T.BTN_JOIN_PRIVATE, f"join:{sid}:{origin}:{page}", style="success")])
    if watch_seasons:
        label = T.BTN_WATCH if owned else T.BTN_WATCH_FREE
        linked = [s for s in watch_seasons if _col(s, "watch_url")]
        if len(watch_seasons) == 1 and linked:  # one season with a link: open it directly
            rows.append([B("watch", label, url=linked[0]["watch_url"], style="success")])
        else:
            rows.append([B("watch", label, f"watch:{sid}:{origin}:{page}", style="success")])
    rows.append([B("star", T.BTN_FAV_DEL if is_fav else T.BTN_FAV_ADD, f"favt:{sid}:{origin}:{page}",
                   style="success" if is_fav else None),
                 B("warn", T.BTN_REPORT, f"rep:{sid}:{origin}:{page}")])
    if admin:
        rows.append([B("edit", "Manage this series", f"admin:edit:{sid}")])
    rows.append([B("back", T.BTN_BACK, back_cb(origin, page)), B("home", T.BTN_HOME, "home")])
    return rows


def watch_rows(sid: int, origin: str, page: int, linked: list) -> list[list[B]]:
    rows = [[B("watch", s["season_name"], url=s["watch_url"], style="success")] for s in linked]
    rows.append([B("back", T.BTN_BACK, f"series:{sid}:{origin}:{page}"), B("home", T.BTN_HOME, "home")])
    return rows


# ---- series card text ----------------------------------------------------
def _visible_len(text: str) -> int:
    return len(html.unescape(re.sub(r"<[^>]+>", "", text)))


def series_text(row, seasons, for_photo: bool, owned: bool = False, pkg_names: list[str] | None = None) -> str:
    """Series card. With a cover photo the text is a caption (max 1024 chars), so it is shortened to fit."""
    whole_free = row["availability"] == "free"
    free_list = free_seasons_of(row, seasons)
    free_ids = {s["id"] for s in free_list}
    free_names = [] if whole_free else [esc(s["season_name"]) for s in free_list]
    title = esc(row["title"])
    desc = (row["description"] or "").strip()
    text = ""
    for cap in ((20, 12, 6) if for_photo else (60,)):
        shown = seasons[:cap]
        lines = [T.season_line(esc(s["season_name"]), s["id"] in free_ids,
                               "" if for_photo else EMO.rich(s["description"] or ""), unlocked=owned) for s in shown]
        if len(seasons) > cap:
            lines.append("…")
        for limit in ((500, 250, 100, 0) if for_photo else (3000,)):
            if not desc:
                desc_html = T.NO_DESC
            elif limit == 0:
                desc_html = ""
            else:
                desc_html = EMO.rich(desc[:limit].rstrip() + ("…" if len(desc) > limit else ""))
            text = T.series_card(title, desc_html, row["availability"], bool(_col(row, "all_packages", False)),
                                 free_names, whole_free, lines, owned, pkg_names)
            if not for_photo or _visible_len(text) <= 1000:
                return text
    return text


# ---- showing a screen ----------------------------------------------------
async def _deliver(target: Message | CallbackQuery, text: str, kb, photo):
    msg = target.message if isinstance(target, CallbackQuery) else None
    if not isinstance(msg, Message):  # fresh /start, or a very old (inaccessible) message
        chat_id = target.from_user.id
        if photo is not None:
            return await app.bot.send_photo(chat_id, photo, caption=text, reply_markup=kb)
        return await app.bot.send_message(chat_id, text, reply_markup=kb)
    if photo is not None and msg.photo:
        return await msg.edit_media(InputMediaPhoto(media=photo, caption=text, parse_mode=ParseMode.HTML),
                                    reply_markup=kb)
    if photo is None and not msg.photo:
        return await msg.edit_text(text, reply_markup=kb)
    # text <-> photo cannot be edited in place: send the new screen, then remove the old one
    if photo is not None:
        sent = await msg.answer_photo(photo, caption=text, reply_markup=kb)
    else:
        sent = await msg.answer(text, reply_markup=kb)
    try:
        await msg.delete()
    except TelegramBadRequest:
        pass
    return sent


async def show(target: Message | CallbackQuery, text_fn, rows: list[list[B]] | None = None, photo=None):
    """Show one screen in place of the current one.

    text_fn is a function returning the HTML text (so it can be rebuilt with normal emoji).
    Tries premium emoji first; if Telegram refuses, retries with normal emoji, then without the photo.
    """
    attempts = []
    if EMO.enabled:
        attempts.append((False, photo is not None))
    attempts.append((True, photo is not None))
    if photo is not None:
        attempts.append((True, False))
    last: Exception | None = None
    for plain, with_photo in attempts:
        token = PLAIN.set(plain)
        try:
            text = text_fn()
            kb = render(rows, plain) if rows else None
            return await _deliver(target, text, kb, photo if with_photo else None)
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return None
            last = exc
            log.warning("Could not show screen (plain=%s, photo=%s): %s", plain, with_photo, exc)
        finally:
            PLAIN.reset(token)
    assert last is not None
    raise last


# ---- welcome screen ------------------------------------------------------
_welcome_file_id: str | None = None


def welcome_photo():
    """Telegram file_id once uploaded, otherwise the local file. None if the file is missing."""
    if _welcome_file_id:
        return _welcome_file_id
    path = Path(WELCOME_IMAGE)
    if not path.is_absolute():
        path = BASE_DIR / path
    if path.is_file():
        return FSInputFile(path)
    log.warning("Welcome image not found at %s - showing the welcome text without a picture.", path)
    return None


async def _show_welcome(target, text_fn, rows) -> None:
    global _welcome_file_id
    sent = await show(target, text_fn, rows, photo=welcome_photo())
    if not _welcome_file_id and isinstance(sent, Message) and sent.photo:
        _welcome_file_id = sent.photo[-1].file_id  # re-use instead of uploading again


async def show_home(target: Message | CallbackQuery) -> None:
    await _show_welcome(target, T.welcome, home_rows(is_admin(target.from_user.id)))


async def show_gate(target: Message | CallbackQuery) -> None:
    rows = [[B("join", T.BTN_JOIN, url=CHANNEL_URL, style="primary")], [B("verify", T.BTN_VERIFY, "verify", style="success")]]
    await _show_welcome(target, T.gate, rows)


# ---- access control ------------------------------------------------------
_member_cache: dict[int, float] = {}


async def member_ok(uid: int, force: bool = False) -> bool:
    """Is the user in the required channel? A positive answer is cached for a few minutes."""
    now = time.monotonic()
    if not force and _member_cache.get(uid, 0.0) > now:
        return True
    try:
        member = await app.bot.get_chat_member(CHANNEL_ID, uid)
        status = str(getattr(member.status, "value", member.status))
        ok = status in {"member", "administrator", "creator"} or (
            status == "restricted" and getattr(member, "is_member", False))
    except Exception as exc:  # if Telegram cannot confirm, access stays locked
        log.warning("Membership check failed for %s: %s", uid, exc)
        return False
    await app.db.set_verified(uid, ok)
    if ok:
        _member_cache[uid] = now + MEMBER_CACHE_SECONDS
    else:
        _member_cache.pop(uid, None)
    return ok


MAINT = {"on": False}              # maintenance mode (toggled in the admin panel, stored in the database)
_restricted: dict[int, bool] = {}   # members with account_status 'restricted' may browse but not open watch links


def is_restricted(uid: int) -> bool:
    return _restricted.get(uid, False)


async def ensure_access(event: Message | CallbackQuery) -> bool:
    """True if the user may continue. Otherwise the right screen (gate / blocked / maintenance) has been shown."""
    user = event.from_user
    status = await app.db.upsert_member(user)
    _restricted[user.id] = status == "restricted"
    if is_admin(user.id):
        return True
    if status == "blocked" or MAINT["on"]:
        text = T.BLOCKED if status == "blocked" else T.MAINTENANCE
        if isinstance(event, CallbackQuery):
            await event.answer(text, show_alert=True)
        else:
            await event.answer(text)
        return False
    if await member_ok(user.id):
        return True
    await show_gate(event)
    if isinstance(event, CallbackQuery):
        await event.answer()
    return False


UPGRADE_FEE_DEFAULT = 5000


async def upgrade_fee() -> int:
    raw = await app.db.get_setting("upgrade_fee")
    return int(raw) if raw and raw.isdigit() else UPGRADE_FEE_DEFAULT


def payment_what(p) -> str:
    """Short plain-text description of what a payment is for."""
    if p["kind"] == "series":
        return p["series_title"] or "series"
    if p["kind"] == "upgrade":
        return f"{(p['from_package'] or '').upper()} → {p['package_code'].upper()}"
    return p["package_code"].upper()


REASON_EN = {"link": "Link not working", "wrong": "Wrong season / episode", "other": "Other problem"}


async def member_owns(uid: int, row) -> tuple[bool, list[str]]:
    """(does this member own the series, package codes the series was picked for). Admins always count as owners."""
    codes = await app.db.series_package_codes(row["id"])
    if is_admin(uid):
        return True, codes
    return owns_series(row, await app.db.entitlements_of(uid), {c.lower() for c in codes}), codes


# ---- series card (used by several screens) -----------------------------------
async def open_series(q: CallbackQuery, sid: int, origin: str, page: int, log: bool = True, notice: str | None = None) -> None:
    """Show a series card: cover, seasons, ownership, favorite state and the right Watch button."""
    uid = q.from_user.id
    admin = is_admin(uid)
    row = await app.db.get_series(sid)
    if not row or (not row["visible"] and not admin):
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    seasons = await app.db.seasons(sid)
    owned, codes = await member_owns(uid, row)
    names = {p["code"]: p["name"] for p in await app.db.packages(True)}
    pkg_names = [names.get(c, c.upper()) for c in codes]
    is_fav = await app.db.is_favorite(uid, sid)
    can_watch = admin or not is_restricted(uid)
    watch = [] if not can_watch else (list(seasons) if owned else free_seasons_of(row, seasons))
    photo = row["cover_file_id"] or None
    can_buy = (not owned) and row["availability"] not in ("free", "updating")
    rows = series_rows(sid, origin, page, admin, watch, owned, is_fav, can_buy, bool(_col(row, "channel_id", None)))
    shown_owned = owned and not admin
    await show(q, lambda: series_text(row, seasons, photo is not None, shown_owned, pkg_names), rows, photo=photo)
    if log:
        await app.db.log_view(uid, sid)
    await q.answer(notice) if notice else await q.answer()
