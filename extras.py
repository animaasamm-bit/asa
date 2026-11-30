"""Customer screens beyond the core catalog: packages, new shelf, saved series, recently viewed,
Watch buttons, problem reports and the account page."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

import texts as T
from ui import (ADMIN_IDS, B, CONTACT_URL, PAGE_SIZE, REASON_EN, app, catalog_rows, ensure_access, esc,
                free_seasons_of, home_only, is_admin, is_restricted, member_owns, open_series, payment_what, render,
                show, watch_rows)

router = Router(name="extras")


def _role(code: str) -> str:
    return code if code in T.TIERS else "packages"


# ---- packages ------------------------------------------------------------
@router.callback_query(F.data == "packages")
async def packages(q: CallbackQuery):
    if not await ensure_access(q):
        return
    pkgs = await app.db.packages()
    counts = await app.db.package_counts()
    included = await app.db.all_package_series()
    titles = [r["title"] for r in included[:12]]
    rows = [[B(_role(p["code"]), p["name"] + (f" · {counts[p['code']]} Series" if counts.get(p["code"]) else ""),
               f"pkg:{p['code']}:0")] for p in pkgs]
    if CONTACT_URL:
        rows.append([B("contact", T.BTN_CONTACT, url=CONTACT_URL, style="primary")])
    rows += home_only()
    await show(q, lambda: T.packages(pkgs, counts, titles, max(0, len(included) - 12)), rows)
    await q.answer()


@router.callback_query(F.data.startswith("pkg:"))
async def package_page(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, code, page = q.data.split(":")
    package = await app.db.get_package(code)
    if not package or not package["visible"]:
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    page = max(0, int(page))
    items, total = await app.db.package_series_page(code, page, PAGE_SIZE)
    if page and not items:
        page = 0
        items, total = await app.db.package_series_page(code, 0, PAGE_SIZE)
    extra = [[B("buy", T.BTN_BUY_PACKAGE, f"buy:p:{code}", style="primary")]]
    if CONTACT_URL:
        extra.append([B("contact", T.BTN_CONTACT, url=CONTACT_URL)])
    extra.append([B("back", T.BTN_BACK, "packages")])
    await show(q, lambda: T.package_detail(package, total), catalog_rows(items, page, total, f"pkg:{code}", f"p{code}", extra))
    await q.answer()


# ---- new shelf, saved series, recently viewed ----------------------------
@router.callback_query(F.data.startswith("new:"))
async def new_shelf(q: CallbackQuery):
    if not await ensure_access(q):
        return
    page = max(0, int(q.data.split(":")[1]))
    items, total = await app.db.new_series_page(page, PAGE_SIZE)
    if page and not items:
        page = 0
        items, total = await app.db.new_series_page(0, PAGE_SIZE)
    await show(q, lambda: T.new_shelf(total), catalog_rows(items, page, total, "new", "n"))
    await q.answer()


@router.callback_query(F.data.startswith("fav:"))
async def favorites(q: CallbackQuery):
    if not await ensure_access(q):
        return
    uid = q.from_user.id
    page = max(0, int(q.data.split(":")[1]))
    items, total = await app.db.favorite_page(uid, page, PAGE_SIZE)
    if page and not items:
        page = 0
        items, total = await app.db.favorite_page(uid, 0, PAGE_SIZE)
    extra = [[B("calendar", T.BTN_RECENT, "recent")]]
    await show(q, lambda: T.favorites_screen(total), catalog_rows(items, page, total, "fav", "f", extra))
    await q.answer()


@router.callback_query(F.data == "recent")
async def recent(q: CallbackQuery):
    if not await ensure_access(q):
        return
    items = await app.db.recent_series(q.from_user.id, PAGE_SIZE)
    await show(q, lambda: T.recent_screen(len(items)),
               catalog_rows(items, 0, len(items), "recent", "r", [[B("back", T.BTN_BACK, "fav:0")]]))
    await q.answer()


@router.callback_query(F.data.startswith("favt:"))
async def favorite_toggle(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, sid, origin, page = q.data.split(":")
    now_saved = await app.db.toggle_favorite(q.from_user.id, int(sid))
    await open_series(q, int(sid), origin, int(page), log=False, notice=T.FAV_ADDED if now_saved else T.FAV_REMOVED)


# ---- watch buttons --------------------------------------------------------
@router.callback_query(F.data.startswith("watch:"))
async def watch_list(q: CallbackQuery):
    """The Watch button: free seasons for everyone, every season for owners. One link per season."""
    if not await ensure_access(q):
        return
    uid = q.from_user.id
    _, sid, origin, page = q.data.split(":")
    row = await app.db.get_series(int(sid))
    if not row or (not row["visible"] and not is_admin(uid)):
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    if is_restricted(uid) and not is_admin(uid):
        return await q.answer(T.NO_ACCESS, show_alert=True)
    seasons = await app.db.seasons(int(sid))
    owned, _codes = await member_owns(uid, row)
    watchable = list(seasons) if owned else free_seasons_of(row, seasons)
    linked = [s for s in watchable if s["watch_url"]]
    if not linked:
        return await q.answer(T.NO_FREE_LINK, show_alert=True)
    missing = [esc(s["season_name"]) for s in watchable if not s["watch_url"]]
    await show(q, lambda: T.free_seasons_screen(esc(row["title"]), missing, owned and not is_admin(uid)),
               watch_rows(int(sid), origin, int(page), linked))
    await q.answer()


# ---- problem reports ------------------------------------------------------
@router.callback_query(F.data.startswith("rep:"))
async def report_menu(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, sid, origin, page = q.data.split(":")
    row = await app.db.get_series(int(sid))
    if not row:
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    rows = [[B("warn", label, f"repdo:{sid}:{code}:{origin}:{page}")] for code, label in T.REPORT_REASONS.items()]
    rows.append([B("back", T.BTN_BACK, f"series:{sid}:{origin}:{page}")])
    await show(q, lambda: T.report_menu(esc(row["title"])), rows)
    await q.answer()


@router.callback_query(F.data.startswith("repdo:"))
async def report_send(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, sid, reason, origin, page = q.data.split(":")
    row = await app.db.get_series(int(sid))
    if not row or reason not in T.REPORT_REASONS:
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    user = q.from_user
    report_id = await app.db.create_report(user.id, int(sid), row["title"], reason)
    if report_id is None:
        notice = T.REPORT_DUPLICATE
    else:
        notice = T.REPORT_THANKS
        who = f"@{user.username}" if user.username else (user.first_name or "member")
        text = (f"⚠️ <b>New problem report #{report_id}</b>\n{esc(row['title'])}\n"
                f"{REASON_EN[reason]}\nFrom: {esc(who)} (<code>{user.id}</code>)")
        kb = render([[B("warn", "Open report", f"admin:rep:{report_id}")]], plain=True)
        for admin_id in ADMIN_IDS:
            try:
                await app.bot.send_message(admin_id, text, reply_markup=kb)
            except Exception:  # an admin who never started the bot cannot be messaged
                pass
    await open_series(q, int(sid), origin, int(page), log=False, notice=notice)


# ---- account --------------------------------------------------------------
async def show_account(q: CallbackQuery, notice: str | None = None) -> None:
    uid = q.from_user.id
    member, _legacy, entitlements = await app.db.account_overview(uid)
    payments = await app.db.payments_of(uid, 6)
    bought = [T.payment_line(f"PAY-{p['id']:06d}", payment_what(p), p["amount_mmk"], p["status"]) for p in payments]
    owned = [f"• {esc(e['entitlement_type'])}: {esc(e['entitlement_key'])}" for e in entitlements]
    joined = f"{member['joined_at']:%Y-%m-%d}"
    try:
        notify_on = bool(member["notify"])
    except (KeyError, IndexError):
        notify_on = True
    rows = [[B("info", f"{T.BTN_REPLY} · PAY-{p['id']:06d}", f"buy:reply:{p['id']}", style="primary")]
            for p in payments if p["status"] == "need_info"]
    rows.append([B("info", T.BTN_NOTIFY_ON if notify_on else T.BTN_NOTIFY_OFF, "notif", style="success" if notify_on else None)])
    rows += home_only()
    await show(q, lambda: T.account(uid, joined, bought, owned, notify_on), rows)
    await q.answer(notice) if notice else await q.answer()


@router.callback_query(F.data == "account")
async def account(q: CallbackQuery):
    if await ensure_access(q):
        await show_account(q)


@router.callback_query(F.data == "notif")
async def notifications(q: CallbackQuery):
    if not await ensure_access(q):
        return
    member, _p, _e = await app.db.account_overview(q.from_user.id)
    now_on = not bool(member["notify"])
    await app.db.set_member_field(q.from_user.id, "notify", now_on)
    await show_account(q, T.NOTIFY_NOW_ON if now_on else T.NOTIFY_NOW_OFF)
