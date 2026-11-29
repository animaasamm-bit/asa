"""Animation by Asa - catalog bot (customer screens, startup, backups)."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, ErrorEvent, Message

import admin
import texts as T
from db import Database
from emoji import EMO, parse_emoji_map
from ui import (B, BACKUP_DIR, BACKUP_RETENTION, CONTACT_URL, DATABASE_URL, EMOJI_MAP, EMOJI_SET,
                ADMIN_IDS, PAGE_SIZE, TOKEN, USE_CUSTOM_EMOJI, app, catalog_rows, ensure_access, esc,
                free_rows, free_seasons_of, home_only, is_admin, member_ok, series_rows, series_text, show, show_home)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("asa_catalog")

router = Router(name="customer")
SEARCH: dict[int, str] = {}  # last search text per user (for paging through results)


class CustomerFlow(StatesGroup):
    searching = State()


class LeaveInputMode(BaseMiddleware):
    """Tapping any button cancels a pending text step (e.g. 'type a series name')."""
    KEEP = ("admin:newav:", "admin:newskip")  # buttons that belong to a running admin step

    async def __call__(self, handler, event, data):
        if not (getattr(event, "data", "") or "").startswith(self.KEEP):
            state = data.get("state")
            if state is not None:
                await state.clear()
        return await handler(event, data)


# ---- screens -------------------------------------------------------------
async def show_catalog(target: Message | CallbackQuery, page: int) -> None:
    page = max(0, page)
    items, total = await app.db.list_series(page, PAGE_SIZE)
    if page and not items:
        page = 0
        items, total = await app.db.list_series(0, PAGE_SIZE)
    await show(target, lambda: T.catalog(total), catalog_rows(items, page, total, "catalog", "c"))


async def show_results(target: Message | CallbackQuery, page: int) -> None:
    query = SEARCH.get(target.from_user.id)
    if not query:
        return await show_catalog(target, 0)
    page = max(0, page)
    items, total = await app.db.list_series(page, PAGE_SIZE, query)
    if page and not items:
        page = 0
        items, total = await app.db.list_series(0, PAGE_SIZE, query)
    if not total:
        rows = [[B("search", T.BTN_SEARCH, "search")], [B("home", T.BTN_HOME, "home")]]
        return await show(target, lambda: T.NO_RESULTS, rows)
    await show(target, lambda: T.search_results(total, esc(query)), catalog_rows(items, page, total, "found", "s"))


# ---- start / help / verify / home ----------------------------------------
@router.message(Command("start"))
async def cmd_start(m: Message, state: FSMContext):
    await state.clear()
    if await ensure_access(m):
        await show_home(m)


@router.message(Command("help"))
async def cmd_help(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(T.HELP)


@router.callback_query(F.data == "verify")
async def verify(q: CallbackQuery):
    status = await app.db.upsert_member(q.from_user)
    if status == "blocked" and not is_admin(q.from_user.id):
        return await q.answer(T.BLOCKED, show_alert=True)
    if is_admin(q.from_user.id) or await member_ok(q.from_user.id, force=True):
        await q.answer(T.VERIFIED)
        await show_home(q)
    else:
        await q.answer(T.NOT_JOINED, show_alert=True)


@router.callback_query(F.data == "home")
async def home(q: CallbackQuery):
    if await ensure_access(q):
        await show_home(q)
        await q.answer()


@router.callback_query(F.data == "noop")
async def noop(q: CallbackQuery):
    await q.answer()


# ---- catalog / search / series ------------------------------------------
@router.callback_query(F.data.startswith("catalog:"))
async def catalog(q: CallbackQuery):
    if not await ensure_access(q):
        return
    await show_catalog(q, int(q.data.split(":")[1]))
    await q.answer()


@router.callback_query(F.data.startswith("found:"))
async def found(q: CallbackQuery):
    if not await ensure_access(q):
        return
    await show_results(q, int(q.data.split(":")[1]))
    await q.answer()


@router.callback_query(F.data == "search")
async def search_start(q: CallbackQuery, state: FSMContext):
    if not await ensure_access(q):
        return
    await state.set_state(CustomerFlow.searching)
    await show(q, T.search_prompt, home_only())
    await q.answer()


@router.message(StateFilter(CustomerFlow.searching), F.text, ~F.text.startswith("/"))
async def search_text(m: Message, state: FSMContext):
    await state.clear()
    if not await ensure_access(m):
        return
    SEARCH[m.from_user.id] = m.text.strip()[:60]
    await show_results(m, 0)


@router.callback_query(F.data.startswith("series:"))
async def show_series(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, sid, origin, page = q.data.split(":")
    row = await app.db.get_series(int(sid))
    if not row or (not row["visible"] and not is_admin(q.from_user.id)):
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    seasons = await app.db.seasons(int(sid))
    photo = row["cover_file_id"] or None
    rows = series_rows(int(sid), origin, int(page), is_admin(q.from_user.id), free_seasons_of(row, seasons))
    await show(q, lambda: series_text(row, seasons, photo is not None), rows, photo=photo)
    await q.answer()


@router.callback_query(F.data.startswith("free:"))
async def show_free(q: CallbackQuery):
    """The 'Watch Free Season' button: one link per free season."""
    if not await ensure_access(q):
        return
    _, sid, origin, page = q.data.split(":")
    row = await app.db.get_series(int(sid))
    if not row or (not row["visible"] and not is_admin(q.from_user.id)):
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    free = free_seasons_of(row, await app.db.seasons(int(sid)))
    linked = [s for s in free if s["watch_url"]]
    if not linked:
        return await q.answer(T.NO_FREE_LINK, show_alert=True)
    missing = [esc(s["season_name"]) for s in free if not s["watch_url"]]
    await show(q, lambda: T.free_seasons_screen(esc(row["title"]), missing), free_rows(int(sid), origin, int(page), linked))
    await q.answer()


# ---- packages / account --------------------------------------------------
@router.callback_query(F.data == "packages")
async def packages(q: CallbackQuery):
    if not await ensure_access(q):
        return
    rows = ([[B("contact", T.BTN_CONTACT, url=CONTACT_URL, style="primary")]] if CONTACT_URL else []) + home_only()
    included = await app.db.all_package_series()
    titles = [r["title"] for r in included[:12]]
    await show(q, lambda: T.packages(titles, max(0, len(included) - 12)), rows)
    await q.answer()


@router.callback_query(F.data == "account")
async def account(q: CallbackQuery):
    if not await ensure_access(q):
        return
    member, purchases, entitlements = await app.db.account_overview(q.from_user.id)
    bought = [f"• {p['package_code']} — {p['amount_mmk']:,} MMK ({T.purchase_status(p['status'])})" for p in purchases]
    owned = [f"• {esc(e['entitlement_key'])}" for e in entitlements]
    joined = f"{member['joined_at']:%Y-%m-%d}"
    await show(q, lambda: T.account(q.from_user.id, joined, bought, owned), home_only())
    await q.answer()


# ---- anything else -------------------------------------------------------
@router.callback_query(F.data.startswith("admin"))
async def not_admin(q: CallbackQuery):
    await q.answer(T.NO_ACCESS, show_alert=True)


@router.message()
async def fallback(m: Message, state: FSMContext):
    await state.clear()
    if await ensure_access(m):
        await show_home(m)


async def on_error(event: ErrorEvent):
    log.error("Unhandled error", exc_info=event.exception)
    update = event.update
    try:
        if update.callback_query:
            await update.callback_query.answer(T.ERROR, show_alert=True)
        elif update.message:
            await update.message.answer(T.ERROR)
    except Exception:
        pass
    return True


# ---- backups -------------------------------------------------------------
async def automatic_backup_loop(db: Database):
    """Write a portable JSON backup to the persistent volume once a day."""
    while True:
        try:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            existing = sorted(BACKUP_DIR.glob("asa_catalog_backup_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            # After a restart, skip if a fresh backup already exists (keeps good backups from being rotated out).
            if not existing or time.time() - existing[0].stat().st_mtime > 6 * 3600:
                payload = await db.export_data()
                target = BACKUP_DIR / f"asa_catalog_backup_{datetime.now():%Y%m%d_%H%M%S}.json"
                target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                for old in sorted(BACKUP_DIR.glob("asa_catalog_backup_*.json"), key=lambda p: p.stat().st_mtime,
                                  reverse=True)[BACKUP_RETENTION:]:
                    old.unlink(missing_ok=True)
                log.info("Automatic database backup saved: %s", target)
        except Exception:
            log.exception("Automatic database backup failed")
        await asyncio.sleep(24 * 60 * 60)


async def main():
    if not TOKEN or not DATABASE_URL:
        raise RuntimeError("BOT_TOKEN and DATABASE_URL must be configured in environment variables")
    app.db = Database(DATABASE_URL)
    await app.db.connect()
    app.bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    if USE_CUSTOM_EMOJI:
        manual = parse_emoji_map(EMOJI_MAP)
        try:  # choices saved from the chat with /setemoji win over the environment variable
            manual.update(parse_emoji_map(await app.db.get_setting("emoji_map") or ""))
        except Exception:
            log.exception("Could not read saved emoji choices")
        await EMO.load(app.bot, EMOJI_SET, manual)
    dp = Dispatcher()
    dp.callback_query.outer_middleware(LeaveInputMode())
    dp.errors.register(on_error)
    dp.include_router(admin.setup(ADMIN_IDS))  # admin first, then customers
    dp.include_router(router)
    backup_task = asyncio.create_task(automatic_backup_loop(app.db))
    try:
        log.info("Catalog bot starting; admins=%s; premium emoji=%s", len(ADMIN_IDS), EMO.enabled)
        await dp.start_polling(app.bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        backup_task.cancel()
        try:
            await backup_task
        except asyncio.CancelledError:
            pass
        await app.bot.session.close()
        await app.db.close()


if __name__ == "__main__":
    asyncio.run(main())
