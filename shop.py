"""Buying: packages, single series and upgrades with a receipt, replies to admin questions,
and buyer-bound private-channel invites (10-minute join-request links)."""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, ChatJoinRequest, Message

import texts as T
from emoji import EMO
from ui import (ADMIN_IDS, B, CONTACT_URL, PAGE_SIZE, app, catalog_rows, ensure_access, esc, home_only, is_admin,
                is_restricted, member_owns, owns_series, payment_what, render, show, show_home, upgrade_fee)

log = logging.getLogger("asa_catalog")
router = Router(name="shop")
E = EMO.tag

MMT = timezone(timedelta(hours=6, minutes=30))     # Myanmar Time (no daylight saving)
RANK = {"premium": 2, "vip": 3, "vvip": 4}
MAX_OPEN_PAYMENTS = 5


class BuyFlow(StatesGroup):
    amount = State()
    reference = State()
    date = State()
    receipt = State()
    confirm = State()
    reply = State()


def today_mmt() -> str:
    return datetime.now(MMT).strftime("%Y-%m-%d")


def parse_date(text: str) -> str | None:
    """2026-11-30, 30/11/2026 or 30-11-2026 -> 2026-11-30 (None if invalid)."""
    value = text.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def parse_amount(text: str) -> int | None:
    digits = re.sub(r"[^\d]", "", text)
    if not digits or len(digits) > 10 or int(digits) <= 0:
        return None
    return int(digits)


def role_of(code: str) -> str:
    return code if code in T.TIERS else "packages"


async def package_offer(pkg, entitlements) -> tuple[str, int, str | None] | None:
    """What a customer would pay for a package: ("package"|"series"|"upgrade", price, upgraded_from) or None if not buyable."""
    code = pkg["code"]
    if code == "basic":                       # BASIC is bought per series, full price
        return "series", pkg["price_mmk"], None
    owned = {str(e["entitlement_key"]).lower() for e in entitlements
             if str(e["entitlement_type"]).lower() in ("package", "membership", "tier")}
    owned_ranked = {k for k in owned if k in RANK}
    if code in owned:
        return None
    best = max((RANK[k] for k in owned_ranked), default=0)
    if RANK.get(code, 0) and RANK[code] <= best:
        return None                           # they already have something at or above this level
    if best:
        from_code = next(k for k in owned_ranked if RANK[k] == best)
        base = await app.db.get_package(from_code)
        price = max(0, pkg["price_mmk"] - (base["price_mmk"] if base else 0)) + await upgrade_fee()
        return "upgrade", price, from_code
    return "package", pkg["price_mmk"], None


# ---- options for one series (from the series card) ---------------------------
@router.callback_query(F.data.startswith("buy:o:"))
async def buy_options(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, _, sid, origin, page = q.data.split(":")
    uid = q.from_user.id
    row = await app.db.get_series(int(sid))
    if not row or not row["visible"] or row["availability"] in ("free", "updating"):
        return await q.answer(T.NOTHING_TO_BUY, show_alert=True)
    owned, codes = await member_owns(uid, row)
    if owned:
        return await q.answer(T.ALREADY_OWNED, show_alert=True)
    entitlements = await app.db.entitlements_of(uid)
    lines, rows = [], []
    for p in await app.db.packages():
        covers = p["code"] == "basic" or owns_series(
            row, [{"entitlement_type": "package", "entitlement_key": p["code"]}], {c.lower() for c in codes})
        offer = await package_offer(p, entitlements) if covers else None
        if not offer:
            continue
        kind, price, frm = offer
        role = role_of(p["code"])
        note = "ဤ Series ၁ ခုတည်း" if kind == "series" else esc(p["description"])
        lines.append(f"{E(role)} {T.fancy(p['name'])} · <b>{T.money(price)}</b>"
                     + (f"\n   {T.DOT} {note}" if note else "")
                     + (f"\n   {T.DOT} Upgrade" if kind == "upgrade" else ""))
        rows.append([B(role, f"{p['name']} · {price:,} MMK", f"buy:st:{kind}:{p['code']}:{sid}:{frm or '-'}")])
    rows.append([B("back", T.BTN_BACK, f"series:{sid}:{origin}:{page}")])
    await show(q, lambda: T.buy_options(esc(row["title"]), lines), rows)
    await q.answer()


# ---- from the Packages screen ---------------------------------------------------
@router.callback_query(F.data.startswith("buy:p:"))
async def buy_package(q: CallbackQuery, state: FSMContext):
    if not await ensure_access(q):
        return
    code = q.data.split(":")[2]
    pkg = await app.db.get_package(code)
    if not pkg or not pkg["visible"]:
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    if code == "basic":
        return await basic_picker(q, 0)
    offer = await package_offer(pkg, await app.db.entitlements_of(q.from_user.id))
    if not offer:
        return await q.answer(T.ALREADY_OWNED, show_alert=True)
    kind, price, frm = offer
    await begin(q, state, kind, code, 0, frm, price)


async def basic_picker(q: CallbackQuery, page: int) -> None:
    page = max(0, page)
    items, total = await app.db.list_series(page, PAGE_SIZE, kind="paid")
    if page and not items:
        page = 0
        items, total = await app.db.list_series(0, PAGE_SIZE, kind="paid")
    rows = [[B("series", r["title"], f"buy:st:series:basic:{r['id']}:-")] for r in items]
    pages = max(1, -(-total // PAGE_SIZE))
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(B("prev", T.BTN_PREV, f"buy:bl:{page - 1}"))
        nav.append(B("", f"{page + 1}/{pages}", "noop"))
        if page + 1 < pages:
            nav.append(B("next", T.BTN_NEXT, f"buy:bl:{page + 1}"))
        rows.append(nav)
    rows.append([B("back", T.BTN_BACK, "packages")])
    pkg = await app.db.get_package("basic")
    price = pkg["price_mmk"] if pkg else 0
    text = (f"{T.head('basic', T.fancy('BASIC') + ' · ' + T.money(price))}\n"
            f"{E('sparkle')} ဝယ်ယူလိုသော Series ၁ ခုကို ရွေးချယ်ပါ။")
    await show(q, lambda: text, rows)
    await q.answer()


@router.callback_query(F.data.startswith("buy:bl:"))
async def buy_basic_page(q: CallbackQuery):
    if await ensure_access(q):
        await basic_picker(q, int(q.data.split(":")[2]))


# ---- start of a purchase --------------------------------------------------------
@router.callback_query(F.data.startswith("buy:st:"))
async def buy_start(q: CallbackQuery, state: FSMContext):
    if not await ensure_access(q):
        return
    _, _, kind, code, sid, frm = q.data.split(":")
    uid = q.from_user.id
    pkg = await app.db.get_package(code)
    if not pkg or not pkg["visible"]:
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    entitlements = await app.db.entitlements_of(uid)
    offer = await package_offer(pkg, entitlements)
    if not offer or offer[0] != kind:
        return await q.answer(T.ALREADY_OWNED if not offer else T.STEP_EXPIRED, show_alert=True)
    if kind == "series":
        row = await app.db.get_series(int(sid))
        if not row or not row["visible"] or row["availability"] in ("free", "updating"):
            return await q.answer(T.NOTHING_TO_BUY, show_alert=True)
        if (await member_owns(uid, row))[0]:
            return await q.answer(T.ALREADY_OWNED, show_alert=True)
    await begin(q, state, kind, code, int(sid), offer[2], offer[1])


async def begin(q: CallbackQuery, state: FSMContext, kind: str, code: str, sid: int, frm: str | None, price: int) -> None:
    uid = q.from_user.id
    if await app.db.open_payment_count(uid) >= MAX_OPEN_PAYMENTS:
        return await q.answer(T.TOO_MANY, show_alert=True)
    pkg = await app.db.get_package(code)
    series_title = ""
    if kind == "series":
        series_title = (await app.db.get_series(sid))["title"]
        what = series_title
    elif kind == "upgrade":
        what = f"{(frm or '').upper()} → {pkg['name']}"
    else:
        what = pkg["name"]
    await state.clear()
    await state.update_data(kind=kind, code=code, sid=sid, frm=frm, expected=price, what=what, series_title=series_title)
    methods = [(k, name) for k, name in T.METHODS.items() if await app.db.get_setting(f"pay:{k}")]
    note = f"\n{T.DOT} Upgrade ကြေး ပါဝင်ပါသည်" if kind == "upgrade" else ""
    if not methods:
        rows = ([[B("contact", T.BTN_CONTACT, url=CONTACT_URL, style="primary")]] if CONTACT_URL else []) + home_only()
        await show(q, lambda: T.NO_PAYMENT_INFO, rows)
        return await q.answer()
    rows = [[B("pay", name, f"buy:m:{k}")] for k, name in methods] + [[B("delete", T.BTN_CANCEL, "buy:cancel")]]
    await show(q, lambda: T.choose_method(esc(what), price, note), rows)
    await q.answer()


@router.callback_query(F.data == "buy:cancel")
async def buy_cancel(q: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_home(q)
    await q.answer(T.CANCELLED)


@router.callback_query(F.data.startswith("buy:m:"))
async def buy_method(q: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    key = q.data.split(":")[2]
    details = await app.db.get_setting(f"pay:{key}")
    if "expected" not in data or key not in T.METHODS or not details:
        return await q.answer(T.STEP_EXPIRED, show_alert=True)
    await state.update_data(method=key)
    await state.set_state(BuyFlow.amount)
    rows = [[B("money", f"{T.BTN_SAME_AMOUNT} · {data['expected']:,}", "buy:same", style="success")],
            [B("delete", T.BTN_CANCEL, "buy:cancel")]]
    await show(q, lambda: T.payment_details(T.METHODS[key], EMO.rich(details), data["expected"]), rows)
    await q.answer()


# ---- amount -> reference -> date -> receipt -> confirm ------------------------------
async def ask_reference(target, state: FSMContext) -> None:
    await state.set_state(BuyFlow.reference)
    await show(target, lambda: T.ASK_REFERENCE, [[B("receipt", T.BTN_NO_REF, "buy:noref")], [B("delete", T.BTN_CANCEL, "buy:cancel")]])


async def ask_date(target, state: FSMContext) -> None:
    await state.set_state(BuyFlow.date)
    await show(target, lambda: T.ASK_DATE, [[B("calendar", T.BTN_TODAY, "buy:today", style="success")], [B("delete", T.BTN_CANCEL, "buy:cancel")]])


async def ask_receipt(target, state: FSMContext) -> None:
    await state.set_state(BuyFlow.receipt)
    await show(target, lambda: T.ASK_RECEIPT, [[B("delete", T.BTN_CANCEL, "buy:cancel")]])


NEEDED = {"kind", "code", "sid", "frm", "expected", "what", "series_title", "method", "amount", "reference", "date",
          "receipt", "receipt_kind", "hash"}


async def show_confirm(target, state: FSMContext) -> None:
    d = await state.get_data()
    if not (NEEDED - {"receipt", "receipt_kind", "hash"}) <= d.keys():     # lost its data (for example after a restart)
        await state.clear()
        return await show(target, lambda: T.STEP_EXPIRED, home_only())
    await state.set_state(BuyFlow.confirm)
    rows = [[B("ok", T.BTN_SUBMIT, "buy:submit", style="success")], [B("delete", T.BTN_CANCEL, "buy:cancel", style="danger")]]
    await show(target, lambda: T.confirm_summary(esc(d["what"]), T.METHODS[d["method"]], d["amount"], d["reference"], d["date"], d["expected"]), rows)


async def in_state(q: CallbackQuery, state: FSMContext, expected: State) -> bool:
    if await state.get_state() != expected.state:
        await q.answer(T.STEP_EXPIRED, show_alert=True)
        return False
    return True


@router.message(StateFilter(BuyFlow), Command("start", "help", "cancel"))
async def leave_flow(m: Message, state: FSMContext):
    await state.clear()
    if await ensure_access(m):
        await show_home(m)


@router.message(StateFilter(BuyFlow.amount), F.text)
async def amount_in(m: Message, state: FSMContext):
    amount = parse_amount(m.text)
    if amount is None:
        return await m.answer(T.INVALID_AMOUNT)
    await state.update_data(amount=amount)
    await ask_reference(m, state)


@router.callback_query(F.data == "buy:same")
async def amount_same(q: CallbackQuery, state: FSMContext):
    if not await in_state(q, state, BuyFlow.amount):
        return
    await state.update_data(amount=(await state.get_data())["expected"])
    await ask_reference(q, state)
    await q.answer()


@router.message(StateFilter(BuyFlow.reference), F.text)
async def reference_in(m: Message, state: FSMContext):
    await state.update_data(reference=m.text.strip()[:60])
    await ask_date(m, state)


@router.callback_query(F.data == "buy:noref")
async def reference_none(q: CallbackQuery, state: FSMContext):
    if not await in_state(q, state, BuyFlow.reference):
        return
    await state.update_data(reference="")
    await ask_date(q, state)
    await q.answer()


@router.message(StateFilter(BuyFlow.date), F.text)
async def date_in(m: Message, state: FSMContext):
    date = parse_date(m.text)
    if date is None:
        return await m.answer(T.INVALID_DATE)
    await state.update_data(date=date)
    await ask_receipt(m, state)


@router.callback_query(F.data == "buy:today")
async def date_today(q: CallbackQuery, state: FSMContext):
    if not await in_state(q, state, BuyFlow.date):
        return
    await state.update_data(date=today_mmt())
    await ask_receipt(q, state)
    await q.answer()


async def fingerprint(file_id: str) -> str:
    """SHA-256 of the receipt image, to spot the same receipt being used twice."""
    try:
        info = await app.bot.get_file(file_id)
        buf = await app.bot.download_file(info.file_path)
        return hashlib.sha256(buf.getvalue() if hasattr(buf, "getvalue") else buf.read()).hexdigest()
    except Exception:
        log.warning("Could not fingerprint the receipt", exc_info=True)
        return ""


@router.message(StateFilter(BuyFlow.receipt), F.photo | F.document)
async def receipt_in(m: Message, state: FSMContext):
    if m.photo:
        file_id, kind = m.photo[-1].file_id, "photo"
    elif (m.document.mime_type or "").startswith("image/"):
        file_id, kind = m.document.file_id, "document"
    else:
        return await m.answer(T.NEED_PHOTO)
    await state.update_data(receipt=file_id, receipt_kind=kind, hash=await fingerprint(file_id))
    await show_confirm(m, state)


@router.message(StateFilter(BuyFlow.receipt), F.text)
async def receipt_text(m: Message):
    await m.answer(T.NEED_PHOTO)


@router.callback_query(F.data == "buy:submit")
async def submit(q: CallbackQuery, state: FSMContext):
    if not await in_state(q, state, BuyFlow.confirm):
        return
    d = await state.get_data()
    user = q.from_user
    if not NEEDED <= d.keys():
        await state.clear()
        return await q.answer(T.STEP_EXPIRED, show_alert=True)
    if await app.db.open_payment_count(user.id) >= MAX_OPEN_PAYMENTS:
        return await q.answer(T.TOO_MANY, show_alert=True)
    warnings = []
    if d["amount"] != d["expected"]:
        warnings.append(f"Amount {d['amount']:,} differs from the price {d['expected']:,}")
    if d["reference"]:
        ids = await app.db.duplicate_payments(d["reference"], "")
        if ids:
            warnings.append("Reference already used in " + ", ".join(f"PAY-{i:06d}" for i in ids))
    ids = await app.db.duplicate_payments("", d["hash"]) if d["hash"] else []
    if ids:
        warnings.append("Same receipt image already used in " + ", ".join(f"PAY-{i:06d}" for i in ids))
    row = await app.db.create_payment({
        "telegram_id": user.id, "kind": d["kind"], "package_code": d["code"], "series_id": d["sid"] or None,
        "series_title": d["series_title"], "from_package": d["frm"], "method": d["method"], "expected_mmk": d["expected"],
        "amount_mmk": d["amount"], "reference": d["reference"], "receipt_date": d["date"], "receipt_file_id": d["receipt"],
        "receipt_kind": d["receipt_kind"], "receipt_hash": d["hash"], "warnings": "\n".join(warnings)})
    code = f"PAY-{row['id']:06d}"
    await app.db.audit(user.id, "payment_submitted", code, f"{payment_what(row)} {d['amount']}")
    await state.clear()
    await notify_admins(row, user)
    await show(q, lambda: T.submitted(code), home_only())
    await q.answer()


async def notify_admins(row, user) -> None:
    who = f"@{user.username}" if getattr(user, "username", None) else (user.first_name or "member")
    text = (f"🧾 <b>New payment PAY-{row['id']:06d}</b>\n{esc(who)} (<code>{row['telegram_id']}</code>)\n"
            f"For: {esc(payment_what(row))}\nMethod: {T.METHODS.get(row['method'], row['method'])}\n"
            f"Amount: {row['amount_mmk']:,} MMK (price {row['expected_mmk']:,})\n"
            f"Reference: {esc(row['reference'] or '-')} · Date: {row['receipt_date']}")
    if row["warnings"]:
        text += "\n⚠️ " + esc(row["warnings"]).replace("\n", "\n⚠️ ")
    kb = render([[B("receipt", "Review payment", f"admin:pay:{row['id']}", style="primary")]], plain=True)
    for admin_id in ADMIN_IDS:
        try:
            if row["receipt_kind"] == "photo" and row["receipt_file_id"]:
                await app.bot.send_photo(admin_id, row["receipt_file_id"], caption=text, reply_markup=kb)
            else:
                await app.bot.send_message(admin_id, text, reply_markup=kb)
                if row["receipt_file_id"]:
                    await app.bot.send_document(admin_id, row["receipt_file_id"])
        except Exception:
            pass   # an admin who never started the bot cannot be messaged


# ---- replying to "more information needed" ---------------------------------------------
@router.callback_query(F.data.startswith("buy:reply:"))
async def reply_start(q: CallbackQuery, state: FSMContext):
    pid = int(q.data.split(":")[2])
    p = await app.db.get_payment(pid)
    if not p or p["telegram_id"] != q.from_user.id or p["status"] != "need_info":
        return await q.answer(T.STEP_EXPIRED, show_alert=True)
    await state.clear()
    await state.set_state(BuyFlow.reply)
    await state.update_data(pid=pid)
    await show(q, lambda: T.ASK_REPLY, [[B("delete", T.BTN_CANCEL, "buy:cancel")]])
    await q.answer()


async def finish_reply(m: Message, state: FSMContext, note: str, photo_id: str | None) -> None:
    pid = (await state.get_data()).get("pid")
    p = await app.db.get_payment(pid) if pid else None
    if not p or p["telegram_id"] != m.from_user.id:
        await state.clear()
        return await m.answer(T.STEP_EXPIRED)
    await app.db.add_customer_note(pid, note)
    await state.clear()
    kb = render([[B("receipt", "Review payment", f"admin:pay:{pid}", style="primary")]], plain=True)
    text = f"💬 Customer replied on PAY-{pid:06d}:\n{esc(note)}"
    for admin_id in ADMIN_IDS:
        try:
            if photo_id:
                await app.bot.send_photo(admin_id, photo_id, caption=text, reply_markup=kb)
            else:
                await app.bot.send_message(admin_id, text, reply_markup=kb)
        except Exception:
            pass
    await show(m, lambda: T.REPLY_SENT, home_only())


@router.message(StateFilter(BuyFlow.reply), F.text)
async def reply_text(m: Message, state: FSMContext):
    await finish_reply(m, state, m.text.strip(), None)


@router.message(StateFilter(BuyFlow.reply), F.photo)
async def reply_photo(m: Message, state: FSMContext):
    await finish_reply(m, state, (m.caption or "(photo)").strip(), m.photo[-1].file_id)


@router.message(StateFilter(BuyFlow))
async def unexpected(m: Message):
    await m.answer(T.STEP_HINT)


# ---- private channel: buyer-bound join-request link ---------------------------------------
@router.callback_query(F.data.startswith("join:"))
async def join_private(q: CallbackQuery):
    if not await ensure_access(q):
        return
    _, sid, origin, page = q.data.split(":")
    uid = q.from_user.id
    row = await app.db.get_series(int(sid))
    if not row or (not row["visible"] and not is_admin(uid)):
        return await q.answer(T.NOT_AVAILABLE, show_alert=True)
    owned, _codes = await member_owns(uid, row)
    if not owned or (is_restricted(uid) and not is_admin(uid)):
        return await q.answer(T.NO_ACCESS, show_alert=True)
    channel_id = row["channel_id"]
    if not channel_id:
        return await q.answer(T.NO_CHANNEL, show_alert=True)
    invite = await app.db.get_active_invite(uid, int(sid))
    if invite:
        link = invite["invite_link"]
    else:
        expires = datetime.now(timezone.utc) + timedelta(minutes=10)
        try:
            created = await app.bot.create_chat_invite_link(channel_id, name=f"u{uid}s{sid}"[:32], expire_date=expires,
                                                            creates_join_request=True)
        except Exception:
            log.warning("Could not create an invite for channel %s", channel_id, exc_info=True)
            return await q.answer(T.CHANNEL_ERROR, show_alert=True)
        link = created.invite_link
        await app.db.save_invite(link, uid, int(sid), channel_id, expires)
    rows = [[B("join", T.BTN_JOIN_NOW, url=link, style="success")],
            [B("back", T.BTN_BACK, f"series:{sid}:{origin}:{page}")]]
    await show(q, lambda: T.private_channel(esc(row["title"])), rows)
    await q.answer()


@router.chat_join_request()
async def on_join_request(req: ChatJoinRequest):
    """Approve only the buyer the link was made for; decline everyone else asking to join a paid channel."""
    chat_id, uid = req.chat.id, req.from_user.id
    if chat_id not in await app.db.paid_channel_ids():
        return                                      # not one of our paid channels: leave it alone
    link = req.invite_link.invite_link if req.invite_link else None
    invite = await app.db.get_invite(link) if link else None
    ok = is_admin(uid)
    if not ok and invite and not invite["used"] and invite["channel_id"] == chat_id and invite["telegram_id"] == uid \
            and invite["expires_at"] > datetime.now(timezone.utc):
        row = await app.db.get_series(invite["series_id"])
        member = await app.db.find_member(str(uid))
        status = member["account_status"] if member else "blocked"
        if row and row["channel_id"] == chat_id and status == "active":
            ok = (await member_owns(uid, row))[0]
    try:
        if ok:
            await app.bot.approve_chat_join_request(chat_id, uid)
            if invite:
                await app.db.mark_invite_used(invite["id"])
                await app.bot.revoke_chat_invite_link(chat_id, link)
            await app.db.audit(uid, "private_join_approved", str(chat_id), "")
        else:
            await app.bot.decline_chat_join_request(chat_id, uid)
            await app.db.audit(uid, "private_join_declined", str(chat_id), "")
    except Exception:
        log.warning("Join request handling failed", exc_info=True)

