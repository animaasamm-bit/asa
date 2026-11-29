from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
)
from aiogram.exceptions import TelegramBadRequest

from db import Database

load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("asa_catalog")

TOKEN = os.getenv("BOT_TOKEN", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")
CHANNEL_ID = os.getenv("CHANNEL_ID", "@Animationbyasa")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/Animationbyasa")
ADMIN_IDS = {
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}
PAGE_SIZE = 6
BACKUP_DIR = Path(os.getenv("BACKUP_DIR", "/app/data/backups"))
BACKUP_RETENTION = max(1, int(os.getenv("BACKUP_RETENTION", "7")))

AVAILABILITY = {
    "free": "Free",
    "basic": "Basic",
    "premium": "Premium",
    "vip": "VIP",
    "vvip": "VVIP",
    "updating": "Updating",
}


class AdminFlow(StatesGroup):
    new_title = State()
    new_description = State()
    new_availability = State()
    new_cover = State()
    edit_value = State()
    season_name = State()
    season_description = State()
    season_edit_name = State()
    season_edit_description = State()


class SearchFlow(StatesGroup):
    query = State()


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


def _truncate(text: str, limit: int = 56) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def home_kb(admin: bool = False):
    rows = [
        [InlineKeyboardButton(text="📚 Browse series", callback_data="catalog:0")],
        [InlineKeyboardButton(text="🔎 Search series", callback_data="search")],
        [InlineKeyboardButton(text="📦 Packages", callback_data="packages")],
        [InlineKeyboardButton(text="👤 My account", callback_data="account")],
    ]
    if admin:
        rows.append([InlineKeyboardButton(text="🛠 Admin panel", callback_data="admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def gate_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📢 Join channel", url=CHANNEL_URL)],
            [InlineKeyboardButton(text="✅ I've Joined — Verify", callback_data="verify")],
        ]
    )


def catalog_kb(rows, page: int, total: int, admin: bool = False, paginate: bool = True):
    buttons = [
        [
            InlineKeyboardButton(
                text=_truncate(f"{r['title']} · {AVAILABILITY.get(r['availability'], 'Updating')}"),
                callback_data=f"series:{r['id']}:{page}",
            )
        ]
        for r in rows
    ]
    nav = []
    if paginate and page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"catalog:{page - 1}"))
    if paginate and (page + 1) * PAGE_SIZE < total:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"catalog:{page + 1}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton(text="🏠 Home", callback_data="home")])
    if admin:
        buttons.append([InlineKeyboardButton(text="🛠 Manage catalog", callback_data="admin:series:0")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def series_actions(sid: int, page: int, admin: bool = False):
    rows = [[InlineKeyboardButton(text="⬅️ Back to catalog", callback_data=f"catalog:{page}")]]
    if admin:
        rows.insert(0, [InlineKeyboardButton(text="✏️ Manage this series", callback_data=f"admin:edit:{sid}:{page}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def member_ok(bot: Bot, db: Database, uid: int) -> tuple[bool, str]:
    """Returns (is_member, reason). reason is 'ok', 'not_member' or 'config_error'."""
    try:
        m = await bot.get_chat_member(CHANNEL_ID, uid)
        ok = m.status in {"member", "administrator", "creator"} or (
            m.status == "restricted" and getattr(m, "is_member", False)
        )
    except TelegramBadRequest as exc:
        text = str(exc).lower()
        if "chat not found" in text or "bot is not a member" in text or "not enough rights" in text:
            log.error("Channel membership check misconfigured: %s", exc)
            return False, "config_error"
        log.warning("Membership check failed for %s: %s", uid, exc)
        return False, "not_member"
    except Exception as exc:
        log.warning("Membership check failed for %s: %s", uid, exc)
        return False, "not_member"

    await db.set_verified(uid, ok)
    return ok, "ok" if ok else "not_member"


async def ensure_access(event: Message | CallbackQuery, bot: Bot, db: Database) -> bool:
    user = event.from_user
    await db.touch_member(user)

    if is_admin(user.id):
        return True

    ok, reason = await member_ok(bot, db, user.id)
    if ok:
        return True

    if reason == "config_error":
        msg = (
            "⚠️ The bot cannot verify channel membership right now. "
            "Please contact the channel administrator."
        )
    else:
        msg = (
            "Please join our Telegram channel first, then press Verify to access the catalog.\n\n"
            "ကျေးဇူးပြု၍ Channel ကို အရင် Join လုပ်ပြီး Verify ကိုနှိပ်ပါ။"
        )

    if isinstance(event, CallbackQuery):
        await event.answer("Please join the channel first.", show_alert=True)
        await event.message.answer(msg, reply_markup=gate_kb())
    else:
        await event.answer(msg, reply_markup=gate_kb())
    return False


async def send_home(target: Message | CallbackQuery, admin: bool):
    text = "🎬 <b>Animation by asa</b>\nသင်ကြည့်ရှုနိုင်သော Series များကို ရှာဖွေပါ။"
    if isinstance(target, CallbackQuery):
        try:
            await target.message.edit_text(text, reply_markup=home_kb(admin))
        except TelegramBadRequest:
            await target.message.answer(text, reply_markup=home_kb(admin))
        await target.answer()
    else:
        await target.answer(text, reply_markup=home_kb(admin))


def admin_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📚 Manage series", callback_data="admin:series:0")],
            [InlineKeyboardButton(text="➕ Add series", callback_data="admin:add")],
            [InlineKeyboardButton(text="📤 Export database", callback_data="admin:export")],
            [InlineKeyboardButton(text="📥 Import database", callback_data="admin:import")],
            [InlineKeyboardButton(text="🏠 Home", callback_data="home")],
        ]
    )


async def automatic_backup_loop(db: Database):
    while True:
        try:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            payload = await db.export_data()
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            target = BACKUP_DIR / f"asa_catalog_backup_{stamp}.json"
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            backups = sorted(
                BACKUP_DIR.glob("asa_catalog_backup_*.json"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old in backups[BACKUP_RETENTION:]:
                old.unlink(missing_ok=True)
            log.info("Automatic database backup saved: %s", target)
        except Exception:
            log.exception("Automatic database backup failed")
        await asyncio.sleep(24 * 60 * 60)


async def main():
    if not TOKEN or not DATABASE_URL:
        raise RuntimeError("BOT_TOKEN and DATABASE_URL must be configured in environment variables")
    if not ADMIN_IDS:
        log.warning(
            "⚠️  ADMIN_IDS is empty — no one will be able to access /admin. "
            "Set ADMIN_IDS to comma-separated numeric Telegram IDs."
        )
    if CHANNEL_ID.startswith("@") and not CHANNEL_URL.rstrip("/").lower().endswith(CHANNEL_ID.lower()):
        log.warning(
            "CHANNEL_ID=%s and CHANNEL_URL=%s look inconsistent — verification may fail.",
            CHANNEL_ID,
            CHANNEL_URL,
        )
    log.info("Backup directory: %s (retention: %s)", BACKUP_DIR, BACKUP_RETENTION)

    db = Database(DATABASE_URL)
    await db.connect()
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()

    # ---------------- basic commands ----------------

    @dp.message(Command("start"))
    async def start(m: Message):
        await db.touch_member(m.from_user)
        if await ensure_access(m, bot, db):
            await send_home(m, is_admin(m.from_user.id))

    @dp.message(Command("help"))
    async def help_cmd(m: Message):
        await m.answer("/start — Open catalog\n/help — Help\n/cancel — Cancel current action\n/admin — Admin panel (admins only)")

    @dp.message(Command("cancel"))
    async def cancel(m: Message, state: FSMContext):
        current = await state.get_state()
        await state.clear()
        if current:
            await m.answer("Cancelled.", reply_markup=home_kb(is_admin(m.from_user.id)))
        else:
            await m.answer("Nothing to cancel.", reply_markup=home_kb(is_admin(m.from_user.id)))

    @dp.message(Command("admin"))
    async def admin_cmd(m: Message):
        if not is_admin(m.from_user.id):
            return await m.answer("Access denied.")
        await m.answer("🛠 <b>Admin panel</b>", reply_markup=admin_kb())

    # ---------------- gate / home ----------------

    @dp.callback_query(F.data == "verify")
    async def verify(q: CallbackQuery):
        await db.touch_member(q.from_user)
        ok, reason = await member_ok(bot, db, q.from_user.id)
        if ok:
            await q.answer("Membership verified!")
            await send_home(q, is_admin(q.from_user.id))
        elif reason == "config_error":
            await q.answer("Bot cannot verify membership right now. Contact admin.", show_alert=True)
        else:
            await q.answer("Membership not found. Join the channel and try again.", show_alert=True)

    @dp.callback_query(F.data == "home")
    async def home(q: CallbackQuery):
        if await ensure_access(q, bot, db):
            await send_home(q, is_admin(q.from_user.id))

    # ---------------- catalog ----------------

    @dp.callback_query(F.data.startswith("catalog:"))
    async def catalog(q: CallbackQuery):
        if not await ensure_access(q, bot, db):
            return
        page = int(q.data.split(":")[1])
        rows, total = await db.list_series(page, PAGE_SIZE)
        try:
            await q.message.edit_text(
                f"📚 <b>Series catalog</b> · {total} titles\nSelect a series:",
                reply_markup=catalog_kb(rows, page, total, is_admin(q.from_user.id)),
            )
        except TelegramBadRequest:
            await q.message.answer(
                f"📚 <b>Series catalog</b> · {total} titles\nSelect a series:",
                reply_markup=catalog_kb(rows, page, total, is_admin(q.from_user.id)),
            )
        await q.answer()

    @dp.callback_query(F.data.startswith("series:"))
    async def show_series(q: CallbackQuery):
        if not await ensure_access(q, bot, db):
            return
        _, sid, page = q.data.split(":")
        row = await db.get_series(int(sid))
        if not row or (not row["visible"] and not is_admin(q.from_user.id)):
            return await q.answer("Series unavailable", show_alert=True)
        seasons = await db.seasons(int(sid))
        season_text = "\n".join(
            f"• {s['season_name']}" + (f" — {s['description']}" if s["description"] else "")
            for s in seasons
        ) or "Not listed yet"
        desc = row["description"] or "Description is being updated."
        text = (
            f"🎬 <b>{row['title']}</b>\n\n{desc}\n\n"
            f"<b>Availability:</b> {AVAILABILITY[row['availability']]}\n"
            f"<b>Seasons:</b>\n{season_text}"
        )
        kb = series_actions(int(sid), int(page), is_admin(q.from_user.id))
        if row["cover_file_id"]:
            try:
                await q.message.answer_photo(row["cover_file_id"], caption=text, reply_markup=kb)
            except TelegramBadRequest:
                await q.message.answer(text, reply_markup=kb)
        else:
            await q.message.answer(text, reply_markup=kb)
        await q.answer()

    # ---------------- packages / account ----------------

    @dp.callback_query(F.data == "packages")
    async def packages(q: CallbackQuery):
        if not await ensure_access(q, bot, db):
            return
        text = (
            "📦 <b>Lifetime packages</b>\n\n"
            "BASIC — 6,000 MMK · One selected series\n"
            "PREMIUM — 15,000 MMK · Premium series access\n"
            "VIP — 25,000 MMK · Premium + Family Guy Season 23 + all BoJack Horseman seasons\n"
            "VVIP — 35,000 MMK · Current and future paid series\n\n"
            "For purchase assistance, contact the channel administrator."
        )
        try:
            await q.message.edit_text(text, reply_markup=home_kb(is_admin(q.from_user.id)))
        except TelegramBadRequest:
            await q.message.answer(text, reply_markup=home_kb(is_admin(q.from_user.id)))
        await q.answer()

    @dp.callback_query(F.data == "account")
    async def account(q: CallbackQuery):
        if not await ensure_access(q, bot, db):
            return
        member = await db.member(q.from_user.id)
        purchases = await db.recent_purchases(q.from_user.id)
        ents = await db.active_entitlements(q.from_user.id)
        ptext = "\n".join(
            f"• {p['package_code']} — {p['amount_mmk']:,} MMK ({p['status']})"
            for p in purchases
        ) or "No purchase records"
        etext = "\n".join(
            f"• {e['entitlement_type']}: {e['entitlement_key']}" for e in ents
        ) or "No active entitlements"
        text = (
            f"👤 <b>Your account</b>\n"
            f"ID: <code>{q.from_user.id}</code>\n"
            f"Joined: {member['joined_at']:%Y-%m-%d}\n"
            f"Channel verified: {'Yes' if member['channel_verified'] else 'No'}\n\n"
            f"<b>Purchases</b>\n{ptext}\n\n"
            f"<b>Access</b>\n{etext}"
        )
        try:
            await q.message.edit_text(text, reply_markup=home_kb(is_admin(q.from_user.id)))
        except TelegramBadRequest:
            await q.message.answer(text, reply_markup=home_kb(is_admin(q.from_user.id)))
        await q.answer()

    # ---------------- customer search (dedicated state) ----------------

    @dp.callback_query(F.data == "search")
    async def search_start(q: CallbackQuery, state: FSMContext):
        if not await ensure_access(q, bot, db):
            return
        await state.set_state(SearchFlow.query)
        await q.message.answer("Send a series title or part of its name to search. /cancel to stop.")
        await q.answer()

    @dp.message(StateFilter(SearchFlow.query), F.text)
    async def search_run(m: Message, state: FSMContext):
        await state.clear()
        query = m.text.strip()
        if not query:
            return await m.answer("Please send a search term.")
        rows, total = await db.list_series(0, PAGE_SIZE, query)
        if not rows:
            return await m.answer("No matching series found.")
        header = f"Search results for “{query}” ({total} match{'es' if total != 1 else ''}):"
        await m.answer(
            header,
            reply_markup=catalog_kb(
                rows, 0, total, is_admin(m.from_user.id), paginate=False
            ),
        )

    # ---------------- admin: series text edits ----------------

    @dp.callback_query(F.data == "admin")
    async def admin_home(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        try:
            await q.message.edit_text("🛠 <b>Admin panel</b>", reply_markup=admin_kb())
        except TelegramBadRequest:
            await q.message.answer("🛠 <b>Admin panel</b>", reply_markup=admin_kb())
        await q.answer()

    @dp.callback_query(F.data.startswith("admin:series:"))
    async def admin_series(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        page = int(q.data.split(":")[2])
        rows, total = await db.list_series(page, PAGE_SIZE, include_hidden=True)
        buttons = [
            [
                InlineKeyboardButton(
                    text=_truncate(f"{r['title']} · {AVAILABILITY.get(r['availability'], 'Updating')}"),
                    callback_data=f"admin:edit:{r['id']}:{page}",
                )
            ]
            for r in rows
        ]
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"admin:series:{page - 1}"))
        if (page + 1) * PAGE_SIZE < total:
            nav.append(InlineKeyboardButton(text="➡️", callback_data=f"admin:series:{page + 1}"))
        if nav:
            buttons.append(nav)
        buttons.append([InlineKeyboardButton(text="➕ Add series", callback_data="admin:add")])
        buttons.append([InlineKeyboardButton(text="⬅️ Admin panel", callback_data="admin")])
        try:
            await q.message.edit_text(
                f"🛠 <b>Manage catalog</b> · {total} titles\nSelect a title:",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )
        except TelegramBadRequest:
            await q.message.answer(
                f"🛠 <b>Manage catalog</b> · {total} titles\nSelect a title:",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )
        await q.answer()

    @dp.callback_query(F.data.startswith("admin:edit:"))
    async def admin_edit(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        parts = q.data.split(":")
        sid = int(parts[2])
        page = int(parts[3]) if len(parts) > 3 else 0
        r = await db.get_series(sid)
        if not r:
            return await q.answer("Not found", show_alert=True)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="Edit title", callback_data=f"admin:field:{sid}:title:{page}"),
                    InlineKeyboardButton(text="Edit description", callback_data=f"admin:field:{sid}:description:{page}"),
                ],
                [
                    InlineKeyboardButton(text="Change availability", callback_data=f"admin:field:{sid}:availability:{page}"),
                    InlineKeyboardButton(text="Change cover", callback_data=f"admin:field:{sid}:cover_file_id:{page}"),
                ],
                [
                    InlineKeyboardButton(text="Show / hide", callback_data=f"admin:field:{sid}:visible:{page}"),
                    InlineKeyboardButton(text="Sort order", callback_data=f"admin:field:{sid}:sort_order:{page}"),
                ],
                [
                    InlineKeyboardButton(text="➕ Add season", callback_data=f"admin:season:add:{sid}"),
                    InlineKeyboardButton(text="📋 Seasons", callback_data=f"admin:season:list:{sid}"),
                ],
                [InlineKeyboardButton(text="🗑 Delete series", callback_data=f"admin:delete:{sid}:{page}")],
                [InlineKeyboardButton(text="⬅️ Back", callback_data=f"admin:series:{page}")],
            ]
        )
        text = (
            f"<b>{r['title']}</b>\n"
            f"Availability: {AVAILABILITY[r['availability']]}\n"
            f"Visible: {r['visible']}\n\n"
            f"Choose what to edit:"
        )
        try:
            await q.message.edit_text(text, reply_markup=kb)
        except TelegramBadRequest:
            await q.message.answer(text, reply_markup=kb)
        await q.answer()

    @dp.callback_query(F.data.startswith("admin:field:"))
    async def admin_field(q: CallbackQuery, state: FSMContext):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        parts = q.data.split(":")
        sid = int(parts[2])
        field = parts[3]
        page = int(parts[4]) if len(parts) > 4 else 0
        await state.set_state(AdminFlow.edit_value)
        await state.update_data(action="edit", sid=sid, field=field, page=page)
        prompt = {
            "title": "Send the new title.",
            "description": "Send the new description (send - to clear it).",
            "availability": "Send: free, basic, premium, vip, vvip or updating.",
            "cover_file_id": "Send a Telegram photo now, or send - to remove the cover.",
            "visible": "Send yes to publish or no to hide.",
            "sort_order": "Send a sort number (lower appears first).",
        }[field]
        await q.message.answer(prompt)
        await q.answer()

    @dp.message(StateFilter(AdminFlow.edit_value), F.photo)
    async def admin_cover_upload(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        data = await state.get_data()
        if data.get("field") != "cover_file_id":
            return
        sid = int(data["sid"])
        page = int(data.get("page", 0))
        await db.update_series(sid, "cover_file_id", m.photo[-1].file_id)
        await state.clear()
        await m.answer(
            "✅ Cover image updated.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Manage series", callback_data=f"admin:edit:{sid}:{page}")],
                    [InlineKeyboardButton(text="Admin panel", callback_data="admin")],
                ]
            ),
        )

    @dp.message(StateFilter(AdminFlow.edit_value), F.text)
    async def handle_edit_text(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            await state.clear()
            return
        data = await state.get_data()
        sid = int(data.get("sid", 0))
        field = data.get("field")
        page = int(data.get("page", 0))
        raw = m.text.strip()

        if field == "availability":
            value = raw.lower()
            if value not in AVAILABILITY:
                return await m.answer("Use one of: free, basic, premium, vip, vvip, updating")
        elif field == "visible":
            lowered = raw.lower()
            if lowered in {"yes", "y", "true", "1", "show", "publish"}:
                value = True
            elif lowered in {"no", "n", "false", "0", "hide", "unpublish"}:
                value = False
            else:
                return await m.answer("Send yes or no.")
        elif field == "sort_order":
            try:
                value = int(raw)
            except ValueError:
                return await m.answer("Send a whole number.")
        elif field == "cover_file_id":
            if raw != "-":
                return await m.answer(
                    "Please send a Telegram photo, or send - to remove the current cover."
                )
            value = None
        elif field == "description":
            value = "" if raw == "-" else raw
        else:  # title
            value = raw
            if not value:
                return await m.answer("Title cannot be empty.")

        await db.update_series(sid, field, value)
        await state.clear()
        await m.answer(
            f"✅ Updated <b>{field}</b>.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Manage series", callback_data=f"admin:edit:{sid}:{page}")],
                    [InlineKeyboardButton(text="Admin panel", callback_data="admin")],
                ]
            ),
        )

    # ---------------- admin: add series ----------------

    @dp.callback_query(F.data == "admin:add")
    async def add_series(q: CallbackQuery, state: FSMContext):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        await state.set_state(AdminFlow.new_title)
        await q.message.answer("Send the new series title. /cancel to stop.")
        await q.answer()

    @dp.message(StateFilter(AdminFlow.new_title), F.text)
    async def add_title(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        title = m.text.strip()
        if not title:
            return await m.answer("Title cannot be empty.")
        await state.update_data(title=title)
        await state.set_state(AdminFlow.new_description)
        await m.answer("Send a short description, or - to leave it blank.")

    @dp.message(StateFilter(AdminFlow.new_description), F.text)
    async def add_desc(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        await state.update_data(description="" if m.text.strip() == "-" else m.text.strip())
        await state.set_state(AdminFlow.new_availability)
        await m.answer("Set availability: free, basic, premium, vip, vvip or updating.")

    @dp.message(StateFilter(AdminFlow.new_availability), F.text)
    async def add_avail(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        v = m.text.strip().lower()
        if v not in AVAILABILITY:
            return await m.answer("Invalid. Use free, basic, premium, vip, vvip or updating.")
        await state.update_data(availability=v)
        await state.set_state(AdminFlow.new_cover)
        await m.answer("Send a cover photo, or send - to skip.")

    @dp.message(StateFilter(AdminFlow.new_cover), F.photo)
    async def add_cover_photo(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        data = await state.get_data()
        try:
            result = await db.create_series(
                data["title"], data["description"], data["availability"], m.photo[-1].file_id
            )
        except Exception as e:
            await state.clear()
            return await m.answer(f"Could not add series: {e}")
        await state.clear()
        await m.answer(
            f"✅ Added series #{result['id']} — {data['title']}",
            reply_markup=admin_kb(),
        )

    @dp.message(StateFilter(AdminFlow.new_cover))
    async def add_cover_other(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        if not m.text or m.text.strip() != "-":
            return await m.answer("Send a Telegram photo or - to skip.")
        data = await state.get_data()
        try:
            result = await db.create_series(
                data["title"], data["description"], data["availability"], None
            )
        except Exception as e:
            await state.clear()
            return await m.answer(f"Could not add series: {e}")
        await state.clear()
        await m.answer(
            f"✅ Added series #{result['id']} — {data['title']}",
            reply_markup=admin_kb(),
        )

    # ---------------- admin: seasons ----------------

    @dp.callback_query(F.data.startswith("admin:season:add:"))
    async def season_add(q: CallbackQuery, state: FSMContext):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        sid = int(q.data.split(":")[3])
        await state.set_state(AdminFlow.season_name)
        await state.update_data(sid=sid)
        await q.message.answer("Send season label, e.g. Season 1 or Special Episodes. /cancel to stop.")
        await q.answer()

    @dp.message(StateFilter(AdminFlow.season_name), F.text)
    async def season_name(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        await state.update_data(season_name=m.text.strip())
        await state.set_state(AdminFlow.season_description)
        await m.answer("Send season description, or - for none.")

    @dp.message(StateFilter(AdminFlow.season_description), F.text)
    async def season_desc(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        d = await state.get_data()
        await db.add_season(
            d["sid"], d["season_name"], "" if m.text.strip() == "-" else m.text.strip()
        )
        await state.clear()
        await m.answer(
            "✅ Season saved.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Manage series", callback_data=f"admin:edit:{d['sid']}:0")]
                ]
            ),
        )

    @dp.callback_query(F.data.startswith("admin:season:list:"))
    async def season_list(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        sid = int(q.data.split(":")[3])
        rows = await db.seasons(sid)
        buttons = []
        for r in rows:
            buttons.append(
                [
                    InlineKeyboardButton(text=f"✏️ {r['season_name']}", callback_data=f"admin:season:edit:{sid}:{r['id']}"),
                    InlineKeyboardButton(text="⬆️", callback_data=f"admin:season:move:{sid}:{r['id']}:up"),
                    InlineKeyboardButton(text="⬇️", callback_data=f"admin:season:move:{sid}:{r['id']}:down"),
                    InlineKeyboardButton(text="🗑", callback_data=f"admin:season:del:{sid}:{r['id']}"),
                ]
            )
        buttons.append([InlineKeyboardButton(text="⬅️ Back", callback_data=f"admin:edit:{sid}:0")])
        text = "Manage seasons: edit, reorder or remove." if rows else "No seasons yet."
        try:
            await q.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        except TelegramBadRequest:
            await q.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        await q.answer()

    @dp.callback_query(F.data.startswith("admin:season:edit:"))
    async def season_edit_start(q: CallbackQuery, state: FSMContext):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        _, _, _, sid, season_id = q.data.split(":")
        rows = await db.seasons(int(sid))
        season = next((x for x in rows if x["id"] == int(season_id)), None)
        if not season:
            return await q.answer("Season not found", show_alert=True)
        await state.update_data(
            sid=int(sid),
            season_id=int(season_id),
            season_name=season["season_name"],
            season_description=season["description"],
        )
        await state.set_state(AdminFlow.season_edit_name)
        await q.message.answer(
            f"Current name: {season['season_name']}\nSend the new name, or - to keep it."
        )
        await q.answer()

    @dp.message(StateFilter(AdminFlow.season_edit_name), F.text)
    async def season_edit_name(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        d = await state.get_data()
        if m.text.strip() != "-":
            await state.update_data(season_name=m.text.strip())
        await state.set_state(AdminFlow.season_edit_description)
        await m.answer(
            f"Current description: {d.get('season_description') or '(empty)'}\n"
            "Send new description, - to keep it, or /clear to remove it."
        )

    @dp.message(StateFilter(AdminFlow.season_edit_description), F.text)
    async def season_edit_desc(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        d = await state.get_data()
        value = m.text.strip()
        description = "" if value == "/clear" else (d.get("season_description", "") if value == "-" else value)
        await db.update_season(d["season_id"], d["season_name"], description)
        await state.clear()
        await m.answer(
            "✅ Season updated.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Manage seasons", callback_data=f"admin:season:list:{d['sid']}")]
                ]
            ),
        )

    @dp.callback_query(F.data.startswith("admin:season:move:"))
    async def season_move(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        _, _, _, sid, season_id, direction = q.data.split(":")
        await db.move_season(int(season_id), direction)
        await q.answer("Order updated")
        rows = await db.seasons(int(sid))
        buttons = []
        for r in rows:
            buttons.append(
                [
                    InlineKeyboardButton(text=f"✏️ {r['season_name']}", callback_data=f"admin:season:edit:{sid}:{r['id']}"),
                    InlineKeyboardButton(text="⬆️", callback_data=f"admin:season:move:{sid}:{r['id']}:up"),
                    InlineKeyboardButton(text="⬇️", callback_data=f"admin:season:move:{sid}:{r['id']}:down"),
                    InlineKeyboardButton(text="🗑", callback_data=f"admin:season:del:{sid}:{r['id']}"),
                ]
            )
        buttons.append([InlineKeyboardButton(text="⬅️ Back", callback_data=f"admin:edit:{sid}:0")])
        try:
            await q.message.edit_text(
                "Manage seasons: edit, reorder or remove.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )
        except TelegramBadRequest:
            pass

    @dp.callback_query(F.data.startswith("admin:season:del:"))
    async def season_delete(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        _, _, _, sid, season_id = q.data.split(":")
        await db.remove_season(int(season_id))
        await q.answer("Season removed")
        rows = await db.seasons(int(sid))
        buttons = []
        for r in rows:
            buttons.append(
                [
                    InlineKeyboardButton(text=f"✏️ {r['season_name']}", callback_data=f"admin:season:edit:{sid}:{r['id']}"),
                    InlineKeyboardButton(text="⬆️", callback_data=f"admin:season:move:{sid}:{r['id']}:up"),
                    InlineKeyboardButton(text="⬇️", callback_data=f"admin:season:move:{sid}:{r['id']}:down"),
                    InlineKeyboardButton(text="🗑", callback_data=f"admin:season:del:{sid}:{r['id']}"),
                ]
            )
        buttons.append([InlineKeyboardButton(text="⬅️ Back", callback_data=f"admin:edit:{sid}:0")])
        try:
            await q.message.edit_text(
                "Manage seasons: edit, reorder or remove." if rows else "No seasons yet.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )
        except TelegramBadRequest:
            pass

    # ---------------- admin: delete series ----------------

    @dp.callback_query(F.data.startswith("admin:delete:"))
    async def delete_ask(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        parts = q.data.split(":")
        sid = int(parts[2])
        page = int(parts[3]) if len(parts) > 3 else 0
        try:
            await q.message.edit_text(
                "Delete this series and its season list? This cannot be undone.",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [InlineKeyboardButton(text="Confirm delete", callback_data=f"admin:deleteconfirm:{sid}:{page}")],
                        [InlineKeyboardButton(text="Cancel", callback_data=f"admin:edit:{sid}:{page}")],
                    ]
                ),
            )
        except TelegramBadRequest:
            pass
        await q.answer()

    @dp.callback_query(F.data.startswith("admin:deleteconfirm:"))
    async def delete_confirm(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        parts = q.data.split(":")
        sid = int(parts[2])
        page = int(parts[3]) if len(parts) > 3 else 0
        await db.delete_series(sid)
        await q.answer("Series deleted")
        try:
            await q.message.edit_text(
                "Series deleted.",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [InlineKeyboardButton(text="⬅️ Manage series", callback_data=f"admin:series:{page}")],
                        [InlineKeyboardButton(text="🏠 Admin panel", callback_data="admin")],
                    ]
                ),
            )
        except TelegramBadRequest:
            pass

    # ---------------- admin: export / import ----------------

    @dp.callback_query(F.data == "admin:export")
    async def export_db(q: CallbackQuery):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        data = await db.export_data()
        path = Path(tempfile.gettempdir()) / f"asa_catalog_backup_{q.from_user.id}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        await q.message.answer_document(
            FSInputFile(path),
            caption="Database export: members, catalog, seasons, purchases and entitlements.",
        )
        path.unlink(missing_ok=True)
        await q.answer("Export ready")

    @dp.callback_query(F.data == "admin:import")
    async def import_prompt(q: CallbackQuery, state: FSMContext):
        if not is_admin(q.from_user.id):
            return await q.answer("Access denied", show_alert=True)
        await state.update_data(awaiting_import=True)
        await q.message.answer(
            "Upload a JSON backup exported by this bot. "
            "Members, series and seasons are merged. Purchases and entitlements already "
            "present (by id) are skipped, not overwritten."
        )
        await q.answer()

    @dp.message(F.document)
    async def import_file(m: Message, state: FSMContext):
        if not is_admin(m.from_user.id):
            return
        d = await state.get_data()
        if not d.get("awaiting_import"):
            return
        if not (m.document.file_name or "").lower().endswith(".json"):
            return await m.answer("Please upload a .json backup file.")
        file = await bot.get_file(m.document.file_id)
        tmp = Path(tempfile.gettempdir()) / f"asa_import_{m.from_user.id}.json"
        await bot.download_file(file.file_path, destination=tmp)
        try:
            payload = json.loads(tmp.read_text(encoding="utf-8"))
            counts = await db.import_data(payload)
            await m.answer(
                "✅ Import complete (merged records):\n"
                + "\n".join(f"{k}: {v}" for k, v in counts.items())
            )
        except Exception as e:
            await m.answer(f"Import failed; transaction rolled back. Details: {e}")
        finally:
            tmp.unlink(missing_ok=True)
            await state.clear()

    # ---------------- fallback ----------------

    @dp.message()
    async def fallback(m: Message, state: FSMContext):
        # Do not swallow messages that belong to an active FSM step.
        if await state.get_state() is not None:
            return
        await db.touch_member(m.from_user)
        if await ensure_access(m, bot, db):
            await m.answer(
                "Use the buttons below to browse the catalog.",
                reply_markup=home_kb(is_admin(m.from_user.id)),
            )

    # ---------------- run ----------------

    backup_task = asyncio.create_task(automatic_backup_loop(db))
    try:
        log.info("Catalog bot starting; admins=%s", len(ADMIN_IDS))
        await dp.start_polling(bot)
    finally:
        backup_task.cancel()
        try:
            await backup_task
        except asyncio.CancelledError:
            pass
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
