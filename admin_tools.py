"""More admin tools (English): package manager, announcements, stats, members, problem reports,
maintenance mode and new-season notifications."""
from __future__ import annotations

import asyncio
import re

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

import texts as T
from emoji import EMO, PLAIN
from ui import B, MAINT, REASON_EN, app, esc, owns_series, render, show, show_home

E = EMO.tag
router = Router(name="admin_tools")
PAGE = 8
_tasks: set[asyncio.Task] = set()   # keeps background sends alive until they finish
DRAFTS: dict[int, dict] = {}        # announcement waiting for the admin's confirmation


class ToolsFlow(StatesGroup):
    pkg_value = State()
    bc_content = State()
    member_lookup = State()
    member_note = State()


def setup(admin_ids) -> Router:
    ids = list(admin_ids)
    router.message.filter(F.from_user.id.in_(ids))
    router.callback_query.filter(F.from_user.id.in_(ids))
    return router


def in_both(build):
    """Build a text twice: with Premium emoji, and with normal emoji (used as a fallback when sending)."""
    custom = build()
    token = PLAIN.set(True)
    try:
        plain = build()
    finally:
        PLAIN.reset(token)
    return custom, plain


def role_of(code: str) -> str:
    return code if code in T.TIERS else "packages"


def pages_of(total: int) -> int:
    return max(1, -(-total // PAGE))


def nav_row(prefix: str, page: int, total: int) -> list[B]:
    nav = []
    if page > 0:
        nav.append(B("prev", "Prev", f"{prefix}:{page - 1}"))
    if pages_of(total) > 1:
        nav.append(B("", f"{page + 1}/{pages_of(total)}", "noop"))
    if page + 1 < pages_of(total):
        nav.append(B("next", "Next", f"{prefix}:{page + 1}"))
    return nav


async def prompt(target, text: str, back: str) -> None:
    await show(target, lambda: text, [[B("back", "Cancel", back)]])


# ---- leaving a step with a command / wrong input -------------------------
@router.message(StateFilter(ToolsFlow), Command("start", "help", "cancel"))
async def leave_flow(m: Message, state: FSMContext):
    await state.clear()
    await show_home(m)


# =========================== package manager ===========================
async def open_packages(target, notice: str = "") -> None:
    pkgs = await app.db.packages(include_hidden=True)
    counts = await app.db.package_counts()
    rows = [[B(role_of(p["code"]), f"{p['name']} · {p['price_mmk']:,} MMK" + ("" if p["visible"] else " · hidden"),
               f"admin:pk:{p['code']}")] for p in pkgs]
    rows.append([B("back", "Back", "admin")])
    head = f"{notice}\n\n" if notice else ""
    text = (f"{head}{E('packages')} <b>Packages</b>\nEdit prices and descriptions, and choose which series each package includes. "
            "Series switched on under “Included in all packages” are in every package automatically.")
    await show(target, lambda: text, rows)


async def open_package(target, code: str, notice: str = "") -> None:
    p = await app.db.get_package(code)
    if not p:
        return await show(target, lambda: "Package not found.", [[B("back", "Back", "admin:pk")]])
    n = (await app.db.package_counts()).get(code, 0)
    head = f"{notice}\n\n" if notice else ""

    def text() -> str:
        return (f"{head}{E(role_of(code))} <b>{esc(p['name'])}</b>\n\n"
                f"Price: {p['price_mmk']:,} MMK\n"
                f"Description: {EMO.rich(p['description']) if p['description'] else '(none)'}\n"
                f"Visible to customers: {'Yes' if p['visible'] else 'No'}\n"
                f"Series included: {n} (chosen here + included in all packages)")

    rows = [[B("edit", "Edit price", f"admin:pkf:{code}:price_mmk"), B("edit", "Edit description", f"admin:pkf:{code}:description")],
            [B("edit", "Rename", f"admin:pkf:{code}:name")],
            [B("catalog", "Choose series", f"admin:pks:{code}:0")],
            [B("eye", "Hide from customers" if p["visible"] else "Show to customers", f"admin:pkv:{code}")],
            [B("back", "Back", "admin:pk")]]
    await show(target, text, rows)


@router.callback_query(F.data == "admin:pk")
async def pk_list(q: CallbackQuery):
    await open_packages(q)
    await q.answer()


@router.callback_query(F.data.startswith("admin:pk:"))
async def pk_open(q: CallbackQuery):
    await open_package(q, q.data.split(":")[2])
    await q.answer()


PK_PROMPTS = {
    "price_mmk": "Send the new price in MMK (numbers only, for example 15000).",
    "description": "Send the new description shown to customers (Burmese is fine). Send - to clear it.",
    "name": "Send the new package name (letters/numbers, up to 20 characters).",
}


@router.callback_query(F.data.startswith("admin:pkf:"))
async def pk_field(q: CallbackQuery, state: FSMContext):
    _, _, code, field = q.data.split(":")
    if field not in PK_PROMPTS:
        return await q.answer("Unknown field", show_alert=True)
    await state.set_state(ToolsFlow.pkg_value)
    await state.update_data(code=code, field=field)
    await prompt(q, PK_PROMPTS[field], f"admin:pk:{code}")
    await q.answer()


@router.message(StateFilter(ToolsFlow.pkg_value), F.text)
async def pk_value(m: Message, state: FSMContext):
    data = await state.get_data()
    code, field = data.get("code"), data.get("field")
    if not code or field not in PK_PROMPTS:
        await state.clear()
        return await open_packages(m)
    raw = m.text.strip()
    if field == "price_mmk":
        digits = raw.replace(",", "").replace(" ", "")
        if not digits.isdigit():
            return await m.answer("Please send numbers only, for example 15000.")
        value = int(digits)
    elif field == "name":
        if not raw or len(raw) > 20:
            return await m.answer("The name must be 1-20 characters.")
        value = raw
    else:
        value = "" if raw == "-" else raw
    await app.db.update_package(code, field, value)
    await app.db.audit(m.from_user.id, "package_changed", code, f"{field}={value}")
    await state.clear()
    await open_package(m, code, "✅ Package updated.")


@router.callback_query(F.data.startswith("admin:pkv:"))
async def pk_visible(q: CallbackQuery):
    code = q.data.split(":")[2]
    p = await app.db.get_package(code)
    if p:
        await app.db.update_package(code, "visible", not p["visible"])
    await open_package(q, code, "✅ Updated.")
    await q.answer()


async def render_pk_series(q: CallbackQuery, code: str, page: int) -> None:
    """Tick list: which series belong to this package."""
    page = max(0, page)
    items, total = await app.db.list_series(page, PAGE, include_hidden=True)
    if page and not items:
        page = 0
        items, total = await app.db.list_series(0, PAGE, include_hidden=True)
    chosen = await app.db.package_series_ids(code)
    rows = []
    for r in items:
        if r["id"] in chosen:
            rows.append([B("ok", r["title"], f"admin:pkt:{code}:{r['id']}:{page}", style="success")])
        elif r["all_packages"]:
            rows.append([B("all", f"{r['title']} · in all packages", f"admin:pkt:{code}:{r['id']}:{page}")])
        else:
            rows.append([B("off", r["title"], f"admin:pkt:{code}:{r['id']}:{page}")])
    nav = nav_row(f"admin:pks:{code}", page, total)
    if nav:
        rows.append(nav)
    rows.append([B("back", "Back", f"admin:pk:{code}")])
    text = (f"{E('catalog')} <b>Series in this package</b>\n"
            "✅ = chosen for this package. 🌟 = already in every package. Tap a series to add or remove it.")
    await show(q, lambda: text, rows)


@router.callback_query(F.data.startswith("admin:pks:"))
async def pk_series(q: CallbackQuery):
    _, _, code, page = q.data.split(":")
    await render_pk_series(q, code, int(page))
    await q.answer()


@router.callback_query(F.data.startswith("admin:pkt:"))
async def pk_toggle(q: CallbackQuery):
    _, _, code, sid, page = q.data.split(":")
    await app.db.toggle_package_series(code, int(sid))
    await render_pk_series(q, code, int(page))
    await q.answer()


# =========================== announcements ===========================
async def deliver(user_ids: list[int], text_custom: str, text_plain: str, photo: str | None,
                  kb_custom, kb_plain) -> tuple[int, int]:
    """Send one message to many members, slowly (Telegram limits bots to ~30 messages per second)."""
    sent = failed = 0
    for uid in user_ids:
        done = False
        for attempt in range(3):
            try:
                variants = [(text_custom, kb_custom), (text_plain, kb_plain)] if EMO.enabled else [(text_plain, kb_plain)]
                for text, kb in variants:
                    try:
                        if photo:
                            await app.bot.send_photo(uid, photo, caption=text, reply_markup=kb)
                        else:
                            await app.bot.send_message(uid, text, reply_markup=kb)
                        done = True
                        break
                    except TelegramBadRequest:
                        continue   # try again with normal emoji
                break
            except TelegramRetryAfter as exc:
                await asyncio.sleep(exc.retry_after + 1)
            except TelegramForbiddenError:
                await app.db.set_member_field(uid, "bot_blocked", True)   # they blocked the bot: skip next time
                break
            except Exception:
                break
        sent += 1 if done else 0
        failed += 0 if done else 1
        await asyncio.sleep(0.05)
    return sent, failed


def start_background(coro) -> None:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


@router.callback_query(F.data == "admin:bc")
async def bc_start(q: CallbackQuery, state: FSMContext):
    await state.set_state(ToolsFlow.bc_content)
    DRAFTS.pop(q.from_user.id, None)
    await prompt(q, "Send the announcement: plain text, or a photo with a caption. "
                    "Emoji you type are upgraded to Premium emoji automatically. Only members with notifications on receive it.",
                 "admin")
    await q.answer()


async def make_draft(m: Message, state: FSMContext, text: str, photo: str | None) -> None:
    if photo and len(text) > 1000:
        return await m.answer("A photo caption can be at most 1000 characters. Please shorten it.")
    if not text and not photo:
        return await m.answer("Please send some text or a photo.")
    await state.clear()
    DRAFTS[m.from_user.id] = {"text": text, "photo": photo}
    n = len(await app.db.reachable_members())
    rows = [[B("ok", f"Send to {n} members", "admin:bcgo", style="success")], [B("delete", "Cancel", "admin:bcno", style="danger")]]
    custom, plain = in_both(lambda: EMO.rich(text) + "\n\n— preview —")
    attempts = [(custom, render(rows)), (plain, render(rows, plain=True))] if EMO.enabled else [(plain, render(rows, plain=True))]
    for body, kb in attempts:
        try:
            if photo:
                await app.bot.send_photo(m.from_user.id, photo, caption=body, reply_markup=kb)
            else:
                await app.bot.send_message(m.from_user.id, body, reply_markup=kb)
            return
        except TelegramBadRequest:
            continue
    await m.answer("Telegram could not show this preview. Try simpler text.")


@router.message(StateFilter(ToolsFlow.bc_content), F.photo)
async def bc_photo(m: Message, state: FSMContext):
    await make_draft(m, state, (m.caption or "").strip(), m.photo[-1].file_id)


@router.message(StateFilter(ToolsFlow.bc_content), F.text)
async def bc_text(m: Message, state: FSMContext):
    await make_draft(m, state, m.text.strip(), None)


@router.callback_query(F.data == "admin:bcno")
async def bc_cancel(q: CallbackQuery):
    DRAFTS.pop(q.from_user.id, None)
    await show(q, lambda: "Announcement cancelled.", admin_back_rows())
    await q.answer()


def admin_back_rows() -> list[list[B]]:
    return [[B("back", "Back to admin", "admin")]]


@router.callback_query(F.data == "admin:bcgo")
async def bc_send(q: CallbackQuery):
    draft = DRAFTS.pop(q.from_user.id, None)
    if not draft:
        return await q.answer("This announcement has expired. Please start again.", show_alert=True)
    recipients = await app.db.reachable_members()
    open_rows = [[B("catalog", T.BTN_CATALOG, "catalog:0", style="primary")]]
    custom, plain = in_both(lambda: EMO.rich(draft["text"]))
    admin_id, text, photo = q.from_user.id, draft["text"], draft["photo"]
    kb_custom, kb_plain = render(open_rows), render(open_rows, plain=True)

    async def job():
        sent, failed = await deliver(recipients, custom, plain, photo, kb_custom, kb_plain)
        await app.db.log_broadcast(admin_id, text, photo, "all", sent, failed)
        try:
            await app.bot.send_message(admin_id, f"✅ Announcement finished.\nDelivered: {sent}\nFailed or blocked: {failed}")
        except Exception:
            pass

    start_background(job())
    await show(q, lambda: f"📣 Sending to {len(recipients)} members in the background. You will get a message when it is done.",
               admin_back_rows())
    await q.answer("Sending…")


# =========================== new-season notifications ===========================
async def audience_for(series_row) -> list[int]:
    """Members who saved the series plus members whose access covers it (new seasons belong to the series)."""
    sid = series_row["id"]
    audience = set(await app.db.followers(sid))
    codes = {c.lower() for c in await app.db.series_package_codes(sid)}
    by_member: dict[int, list] = {}
    for e in await app.db.owners_candidates():
        by_member.setdefault(e["telegram_id"], []).append(e)
    audience |= {tid for tid, ents in by_member.items() if owns_series(series_row, ents, codes)}
    return sorted(audience)


@router.callback_query(F.data.startswith("admin:notify:"))
async def notify_ask(q: CallbackQuery):
    _, _, sid, season_id = q.data.split(":")
    row = await app.db.get_series(int(sid))
    season = await app.db.get_season(int(season_id))
    if not row or not season:
        return await q.answer("Not found", show_alert=True)
    n = len(await audience_for(row))
    rows = [[B("join", f"Send to {n} members", f"admin:notifygo:{sid}:{season_id}", style="success")] if n else [],
            [B("back", "Cancel", f"admin:season:view:{sid}:{season_id}")]]
    rows = [r for r in rows if r]
    text = (f"{E('join')} <b>Tell members about {esc(season['season_name'])}?</b>\n{esc(row['title'])}\n\n"
            f"Audience: members who saved this series or whose access covers it ({n}). "
            "Members who turned notifications off are not included.")
    await show(q, lambda: text, rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:notifygo:"))
async def notify_send(q: CallbackQuery):
    _, _, sid, season_id = q.data.split(":")
    row = await app.db.get_series(int(sid))
    season = await app.db.get_season(int(season_id))
    if not row or not season:
        return await q.answer("Not found", show_alert=True)
    audience = await audience_for(row)
    custom, plain = in_both(lambda: T.new_season_message(esc(row["title"]), esc(season["season_name"])))
    rows = [[B("series", T.BTN_OPEN_SERIES, f"series:{sid}:c:0", style="primary")]]
    admin_id = q.from_user.id
    kb_custom, kb_plain = render(rows), render(rows, plain=True)

    async def job():
        sent, failed = await deliver(audience, custom, plain, None, kb_custom, kb_plain)
        await app.db.log_broadcast(admin_id, f"New season: {row['title']} - {season['season_name']}", None, "season", sent, failed)
        try:
            await app.bot.send_message(admin_id, f"✅ Season notification finished.\nDelivered: {sent}\nFailed or blocked: {failed}")
        except Exception:
            pass

    start_background(job())
    await show(q, lambda: f"📣 Notifying {len(audience)} members in the background.", [[B("back", "Back", f"admin:season:view:{sid}:{season_id}")]])
    await q.answer("Sending…")


# =========================== stats ===========================
@router.callback_query(F.data == "admin:stats")
async def stats(q: CallbackQuery):
    s = await app.db.stats()
    m = s["members"]
    top = "\n".join(f"{i}. {esc(r['title'])} — {r['n']}" for i, r in enumerate(s["top"], 1)) or "no views yet"
    nores = "\n".join(f"• “{esc(r['q'])}” ×{r['n']}" for r in s["nores"]) or "none"
    bc = s["last_broadcast"]
    last = f"{bc['sent']} delivered, {bc['failed']} failed ({bc['created_at']:%Y-%m-%d})" if bc else "none yet"
    text = (f"{E('stats')} <b>Stats</b>\n\n"
            f"Members: {m['total']} (can be messaged: {m['reachable']})\n"
            f"New: {m['new7']} in 7 days · {m['new30']} in 30 days\n"
            f"Active in the last 7 days: {m['active7']}\n"
            f"Blocked: {m['blocked']} · Restricted: {m['restricted']} · Notifications off: {m['muted']}\n"
            f"Saved series (favorites): {s['favorites']}\n"
            f"Open problem reports: {s['reports']}\n\n"
            f"<b>Most viewed series (30 days)</b>\n{top}\n\n"
            f"<b>Searches with no result (30 days)</b>\n{nores}\n\n"
            f"Last announcement: {last}")
    await show(q, lambda: text, admin_back_rows())
    await q.answer()


# =========================== members ===========================
async def open_member(target, tid: int, notice: str = "") -> None:
    m = await app.db.find_member(str(tid))
    if not m:
        return await show(target, lambda: "Member not found.", admin_back_rows())
    ents = await app.db.entitlements_of(tid)
    pkgs = await app.db.packages(include_hidden=True)
    cur = m["account_status"]
    head = f"{notice}\n\n" if notice else ""

    def text() -> str:
        name = esc(f"{m['first_name'] or ''} {m['last_name'] or ''}".strip()) or "(no name)"
        user = f"@{esc(m['username'])}" if m["username"] else "(no username)"
        access = "\n".join(f"• {esc(e['entitlement_type'])}: {esc(e['entitlement_key'])}" for e in ents) or "none"
        return (f"{head}{E('members')} <b>{name}</b> · {user}\nID: <code>{tid}</code>\n\n"
                f"Status: <b>{cur}</b>\n"
                f"Joined: {m['joined_at']:%Y-%m-%d} · Last seen: {m['last_seen_at']:%Y-%m-%d}\n"
                f"Notifications: {'on' if m['notify'] else 'off'}"
                f"{' · has blocked the bot' if m['bot_blocked'] else ''}\n"
                f"Note: {esc(m['notes']) if m['notes'] else '(none)'}\n\n"
                f"<b>Access</b>\n{access}\n\n"
                "Restricted = can browse but gets no Watch links. Blocked = cannot use the bot.")

    rows = [[B("ok", "Active", f"admin:memst:{tid}:active", style="success" if cur == "active" else None),
             B("lock", "Restricted", f"admin:memst:{tid}:restricted", style="primary" if cur == "restricted" else None),
             B("delete", "Block", f"admin:memst:{tid}:blocked", style="danger" if cur == "blocked" else None)],
            [B("edit", "Edit note", f"admin:memnote:{tid}")]]
    grant = [B(role_of(p["code"]), f"Grant {p['name']}", f"admin:memgp:{tid}:{p['code']}") for p in pkgs]
    rows += [grant[i:i + 2] for i in range(0, len(grant), 2)]
    rows.append([B("series", "Grant a series", f"admin:memgs:{tid}:0")])
    rows += [[B("delete", f"Revoke {e['entitlement_type']}: {e['entitlement_key']}", f"admin:memrv:{tid}:{e['id']}")] for e in ents]
    rows.append([B("back", "Back", "admin")])
    await show(target, text, rows)


@router.callback_query(F.data == "admin:mem")
async def mem_start(q: CallbackQuery, state: FSMContext):
    await state.set_state(ToolsFlow.member_lookup)
    await prompt(q, "Send the member's Telegram ID (numbers) or @username. They must have started this bot before.", "admin")
    await q.answer()


@router.message(StateFilter(ToolsFlow.member_lookup), F.text)
async def mem_lookup(m: Message, state: FSMContext):
    found = await app.db.find_member(m.text)
    if not found:
        return await m.answer("No member found. Send a Telegram ID or @username of someone who has started the bot.")
    await state.clear()
    await open_member(m, found["telegram_id"])


@router.callback_query(F.data.startswith("admin:mem:"))
async def mem_open(q: CallbackQuery):
    await open_member(q, int(q.data.split(":")[2]))
    await q.answer()


@router.callback_query(F.data.startswith("admin:memst:"))
async def mem_status(q: CallbackQuery):
    _, _, tid, status = q.data.split(":")
    if status not in ("active", "restricted", "blocked"):
        return await q.answer("Unknown status", show_alert=True)
    await app.db.set_member_field(int(tid), "account_status", status)
    await app.db.audit(q.from_user.id, "member_status", tid, status)
    await open_member(q, int(tid), f"✅ Status is now {status}.")
    await q.answer()


@router.callback_query(F.data.startswith("admin:memnote:"))
async def mem_note_start(q: CallbackQuery, state: FSMContext):
    tid = int(q.data.split(":")[2])
    await state.set_state(ToolsFlow.member_note)
    await state.update_data(tid=tid)
    await prompt(q, "Send a private note about this member (only admins see it). Send - to clear it.", f"admin:mem:{tid}")
    await q.answer()


@router.message(StateFilter(ToolsFlow.member_note), F.text)
async def mem_note_save(m: Message, state: FSMContext):
    tid = (await state.get_data()).get("tid")
    if tid is None:
        await state.clear()
        return await show(m, lambda: "This step has expired.", admin_back_rows())
    value = "" if m.text.strip() == "-" else m.text.strip()[:500]
    await app.db.set_member_field(tid, "notes", value)
    await state.clear()
    await open_member(m, tid, "✅ Note saved.")


@router.callback_query(F.data.startswith("admin:memgp:"))
async def mem_grant_package(q: CallbackQuery):
    _, _, tid, code = q.data.split(":")
    await app.db.grant_entitlement(int(tid), "package", code.upper())
    await app.db.audit(q.from_user.id, "grant_package", tid, code.upper())
    await open_member(q, int(tid), f"✅ Granted package {code.upper()}.")
    await q.answer()


@router.callback_query(F.data.startswith("admin:memgs:"))
async def mem_grant_series_list(q: CallbackQuery):
    _, _, tid, page = q.data.split(":")
    page = max(0, int(page))
    items, total = await app.db.list_series(page, PAGE, include_hidden=True)
    rows = [[B("series", r["title"], f"admin:memgst:{tid}:{r['id']}")] for r in items]
    nav = nav_row(f"admin:memgs:{tid}", page, total)
    if nav:
        rows.append(nav)
    rows.append([B("back", "Cancel", f"admin:mem:{tid}")])
    await show(q, lambda: f"{E('series')} <b>Grant which series?</b>", rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:memgst:"))
async def mem_grant_series(q: CallbackQuery):
    _, _, tid, sid = q.data.split(":")
    row = await app.db.get_series(int(sid))
    if not row:
        return await q.answer("Series not found", show_alert=True)
    await app.db.grant_entitlement(int(tid), "series", str(row["id"]))
    await app.db.audit(q.from_user.id, "grant_series", tid, row["title"])
    await open_member(q, int(tid), f"✅ Granted “{esc(row['title'])}”.")
    await q.answer()


@router.callback_query(F.data.startswith("admin:memrv:"))
async def mem_revoke(q: CallbackQuery):
    _, _, tid, ent_id = q.data.split(":")
    await app.db.revoke_entitlement(int(ent_id))
    await app.db.audit(q.from_user.id, "revoke_access", tid, ent_id)
    await open_member(q, int(tid), "✅ Access removed.")
    await q.answer()


# =========================== problem reports ===========================
async def render_reports(q: CallbackQuery, page: int) -> None:
    page = max(0, page)
    items, total = await app.db.reports_page(page, PAGE)
    if page and not items:
        page = 0
        items, total = await app.db.reports_page(0, PAGE)
    rows = [[B("warn", f"#{r['id']} {r['series_title']} · {REASON_EN.get(r['reason'], r['reason'])}", f"admin:rep:{r['id']}")] for r in items]
    nav = nav_row("admin:reports", page, total)
    if nav:
        rows.append(nav)
    rows.append([B("back", "Back", "admin")])
    text = f"{E('warn')} <b>Problem reports</b> · {total} open" + ("" if total else "\nNothing to fix right now.")
    await show(q, lambda: text, rows)


@router.callback_query(F.data.startswith("admin:reports:"))
async def reports_list(q: CallbackQuery):
    await render_reports(q, int(q.data.split(":")[2]))
    await q.answer()


@router.callback_query(F.data.startswith("admin:rep:"))
async def report_open(q: CallbackQuery):
    rid = int(q.data.split(":")[2])
    r = await app.db.get_report(rid)
    if not r:
        return await q.answer("Report not found", show_alert=True)
    who = await app.db.find_member(str(r["telegram_id"]))
    user = (f"@{who['username']}" if who and who["username"] else str(r["telegram_id"]))
    text = (f"{E('warn')} <b>Report #{rid}</b> · {r['status']}\n\n{esc(r['series_title'])}\n"
            f"Problem: {REASON_EN.get(r['reason'], r['reason'])}\nFrom: {esc(user)} (<code>{r['telegram_id']}</code>)\n"
            f"Sent: {r['created_at']:%Y-%m-%d %H:%M}")
    rows = []
    if r["series_id"]:
        rows.append([B("edit", "Open the series", f"admin:edit:{r['series_id']}")])
    if r["status"] == "open":
        rows.append([B("ok", "Fixed — tell the member", f"admin:repdone:{rid}:1", style="success")])
        rows.append([B("ok", "Fixed — don't message", f"admin:repdone:{rid}:0")])
    rows.append([B("back", "Back", "admin:reports:0")])
    await show(q, lambda: text, rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:repdone:"))
async def report_done(q: CallbackQuery):
    _, _, rid, tell = q.data.split(":")
    r = await app.db.get_report(int(rid))
    if not r:
        return await q.answer("Report not found", show_alert=True)
    await app.db.resolve_report(int(rid))
    if tell == "1":
        try:
            await app.bot.send_message(r["telegram_id"], T.report_fixed_message(esc(r["series_title"])))
        except Exception:
            pass
    await render_reports(q, 0)
    await q.answer("Marked as fixed")


# =========================== maintenance mode ===========================
@router.callback_query(F.data == "admin:maint")
async def maintenance(q: CallbackQuery):
    MAINT["on"] = not MAINT["on"]
    await app.db.set_setting("maintenance", "1" if MAINT["on"] else "0")
    from admin import admin_rows, t_admin
    await show(q, t_admin, admin_rows())
    await q.answer("Maintenance mode is ON: customers see a notice." if MAINT["on"] else "Maintenance mode is OFF.", show_alert=True)


# ---- anything else while a step is waiting --------------------------------
@router.message(StateFilter(ToolsFlow))
async def unexpected_input(m: Message):
    await m.answer("That is not what I was waiting for. Send the requested item, or tap Cancel on the message above.")
