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
import admin_pay
import admin_tools
import extras
import shop
import texts as T
from db import Database
from emoji import EMO, parse_emoji_map
from ui import (B, BACKUP_DIR, BACKUP_RETENTION, DATABASE_URL, EMOJI_MAP, EMOJI_SET, ADMIN_IDS, MAINT, PAGE_SIZE,
                TOKEN, USE_CUSTOM_EMOJI, app, catalog_rows, ensure_access, esc, home_only, is_admin, member_ok,
                open_series, show, show_home)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("asa_catalog")

router = Router(name="customer")
SEARCH: dict[int, str] = {}  # last search text per user (for paging through results)


class CustomerFlow(StatesGroup):
    searching = State()


class LeaveInputMode(BaseMiddleware):
    """Tapping any button cancels a pending text step (e.g. 'type a series name')."""
    KEEP = ("admin:newav:", "admin:newskip", "buy:")  # buttons that belong to a running admin step

    async def __call__(self, handler, event, data):
        if not (getattr(event, "data", "") or "").startswith(self.KEEP):
            state = data.get("state")
            if state is not None:
                await state.clear()
        return await handler(event, data)


# ---- screens -------------------------------------------------------------
async def show_catalog(target: Message | CallbackQuery, page: int, kind: str | None = None) -> None:
    page = max(0, page)
    items, total = await app.db.list_series(page, PAGE_SIZE, kind=kind)
    if page and not items:
        page = 0
        items, total = await app.db.list_series(0, PAGE_SIZE, kind=kind)
    if kind is None:
        extra = [[B("free", T.BTN_FILTER_FREE, "cf:free:0"), B("paid", T.BTN_FILTER_PAID, "cf:paid:0")]]
        rows = catalog_rows(items, page, total, "catalog", "c", extra if total else None)
    else:
        rows = catalog_rows(items, page, total, f"cf:{kind}", "x" if kind == "free" else "y",
                            [[B("catalog", T.BTN_ALL, "catalog:0")]])
    await show(target, lambda: T.catalog(total), rows)


async def show_results(target: Message | CallbackQuery, page: int, log: bool = False) -> None:
    query = SEARCH.get(target.from_user.id)
    if not query:
        return await show_catalog(target, 0)
    page = max(0, page)
    items, total = await app.db.list_series(page, PAGE_SIZE, query)
    if log:
        await app.db.log_search(target.from_user.id, query, total)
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


@router.callback_query(F.data.startswith("cf:"))
async def catalog_filter(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, kind, page = q.data.split(":")
    if kind not in ("free", "paid"):
        return await q.answer()
    await show_catalog(q, int(page), kind)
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
    await show_results(m, 0, log=True)


@router.callback_query(F.data.startswith("series:"))
async def show_series(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, sid, origin, page = q.data.split(":")
    await open_series(q, int(sid), origin, int(page))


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
            await db.prune_logs()   # views and searches older than 90 days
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
    MAINT["on"] = (await app.db.get_setting("maintenance")) == "1"
    dp = Dispatcher()
    dp.callback_query.outer_middleware(LeaveInputMode())
    dp.errors.register(on_error)
    dp.include_router(admin.setup(ADMIN_IDS))        # admin screens first ...
    dp.include_router(admin_tools.setup(ADMIN_IDS))
    dp.include_router(admin_pay.setup(ADMIN_IDS))
    dp.include_router(shop.router)                   # ... then buying ...
    dp.include_router(extras.router)                 # ... customer extras ...
    dp.include_router(router)                        # ... and the core customer handlers (with the catch-all) last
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
