"""Admin: payment review, buyer search, reports and Excel export, settings (payment methods, upgrade fee,
thank-you letters), audit log, announcement history and private-channel mapping. English."""
from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message

import texts as T
from admin_tools import PAGE, admin_back_rows, deliver, in_both, nav_row, prompt
from emoji import EMO
from shop import MMT
from ui import B, CONTACT_URL, UPGRADE_FEE_DEFAULT, app, esc, payment_what, render, show, show_home, upgrade_fee

E = EMO.tag
router = Router(name="admin_pay")
STATUS_EN = {"pending": "Pending", "approved": "Approved", "rejected": "Rejected", "need_info": "Needs info"}
SEARCH_Q: dict[int, str] = {}


class PayFlow(StatesGroup):
    reject_reason = State()
    ask_info = State()
    search = State()
    method_value = State()
    fee_value = State()
    text_value = State()      # thank-you letters (default or per series)
    channel_value = State()


def setup(admin_ids) -> Router:
    ids = list(admin_ids)
    router.message.filter(F.from_user.id.in_(ids))
    router.callback_query.filter(F.from_user.id.in_(ids))
    return router


def code_of(pid: int) -> str:
    return f"PAY-{pid:06d}"


def when(dt) -> str:
    return dt.astimezone(MMT).strftime("%Y-%m-%d %H:%M") if dt else "-"


@router.message(StateFilter(PayFlow), Command("start", "help", "cancel"))
async def leave_flow(m: Message, state: FSMContext):
    await state.clear()
    await show_home(m)


# =========================== payment review ===========================
@router.callback_query(F.data == "admin:pay")
async def pay_hub(q: CallbackQuery):
    counts = await app.db.payment_counts()
    rows = [[B("receipt", f"Pending ({counts.get('pending', 0)})", "admin:payl:pending:0", style="primary" if counts.get("pending") else None)],
            [B("info", f"Needs info ({counts.get('need_info', 0)})", "admin:payl:need_info:0")],
            [B("catalog", "All payments", "admin:payl:all:0"), B("search", "Search buyer", "admin:payq")],
            [B("back", "Back", "admin")]]
    text = (f"{E('pay')} <b>Payments</b>\nApproved: {counts.get('approved', 0)} · Rejected: {counts.get('rejected', 0)}\n"
            "Open a payment to see the receipt, then approve, reject or ask for more information.")
    await show(q, lambda: text, rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:payl:"))
async def pay_list(q: CallbackQuery):
    _, _, status, page = q.data.split(":")
    page = max(0, int(page))
    items, total = await app.db.payments_page(status, page, PAGE)
    if page and not items:
        page = 0
        items, total = await app.db.payments_page(status, 0, PAGE)
    rows = [[B("receipt", f"{code_of(p['id'])} · {payment_what(p)} · {p['amount_mmk']:,}"
               + ("" if status != "all" else f" · {STATUS_EN.get(p['status'], p['status'])}"), f"admin:pay:{p['id']}")] for p in items]
    nav = nav_row(f"admin:payl:{status}", page, total)
    if nav:
        rows.append(nav)
    rows.append([B("back", "Back", "admin:pay")])
    title = {"pending": "Pending payments", "need_info": "Waiting for the customer", "all": "All payments"}.get(status, "Payments")
    text = f"{E('receipt')} <b>{title}</b> · {total}" + ("" if total else "\nNothing here.")
    await show(q, lambda: text, rows)
    await q.answer()


async def open_payment(target, pid: int, notice: str = "") -> None:
    p = await app.db.get_payment(pid)
    if not p:
        return await show(target, lambda: "Payment not found.", [[B("back", "Back", "admin:pay")]])
    member = await app.db.find_member(str(p["telegram_id"]))
    who = (f"@{member['username']}" if member and member["username"] else str(p["telegram_id"]))
    head = f"{notice}\n\n" if notice else ""

    def text() -> str:
        lines = [f"{head}{E('receipt')} <b>{code_of(pid)}</b> · {STATUS_EN.get(p['status'], p['status'])}",
                 f"Buyer: {esc(who)} (<code>{p['telegram_id']}</code>)",
                 f"For: {esc(payment_what(p))} ({p['kind']})",
                 f"Method: {T.METHODS.get(p['method'], p['method'])}",
                 f"Paid: {p['amount_mmk']:,} MMK · price {p['expected_mmk']:,}",
                 f"Reference: {esc(p['reference'] or '-')} · Date: {p['receipt_date']}",
                 f"Submitted: {when(p['created_at'])}"]
        if p["warnings"]:
            lines.append("⚠️ " + esc(p["warnings"]).replace("\n", " · "))
        if p["customer_note"]:
            lines.append("Customer: " + esc(p["customer_note"][:200]))
        if p["note"]:
            lines.append("Note: " + esc(p["note"][:200]))
        return "\n".join(lines)

    rows = []
    if p["status"] in ("pending", "need_info"):
        rows.append([B("ok", "Approve", f"admin:payok:{pid}", style="success"), B("delete", "Reject", f"admin:payno:{pid}", style="danger")])
        rows.append([B("info", "Ask for more information", f"admin:payask:{pid}")])
    if p["receipt_kind"] == "document" and p["receipt_file_id"]:
        rows.append([B("receipt", "View receipt file", f"admin:payfile:{pid}")])
    rows.append([B("members", "Buyer profile", f"admin:mem:{p['telegram_id']}")])
    rows.append([B("back", "Back", f"admin:payl:{p['status'] if p['status'] in ('pending', 'need_info') else 'all'}:0")])
    photo = p["receipt_file_id"] if p["receipt_kind"] == "photo" and p["receipt_file_id"] else None
    await show(target, text, rows, photo=photo)


@router.callback_query(F.data.startswith("admin:pay:"))
async def pay_open(q: CallbackQuery):
    await open_payment(q, int(q.data.split(":")[2]))
    await q.answer()


@router.callback_query(F.data.startswith("admin:payfile:"))
async def pay_file(q: CallbackQuery):
    p = await app.db.get_payment(int(q.data.split(":")[2]))
    if p and p["receipt_file_id"]:
        await app.bot.send_document(q.from_user.id, p["receipt_file_id"])
    await q.answer()


@router.callback_query(F.data.startswith("admin:payok:"))
async def pay_approve_ask(q: CallbackQuery):
    pid = int(q.data.split(":")[2])
    p = await app.db.get_payment(pid)
    if not p:
        return await q.answer("Not found", show_alert=True)
    rows = [[B("ok", "Yes, approve", f"admin:payyes:{pid}", style="success"), B("back", "Cancel", f"admin:pay:{pid}")]]
    text = (f"{E('warn')} Approve <b>{code_of(pid)}</b> — {esc(payment_what(p))}, {p['amount_mmk']:,} MMK?\n"
            "The customer gets access immediately and a thank-you message.")
    await show(q, lambda: text, rows)
    await q.answer()


async def grant_for(p) -> bool:
    if p["kind"] == "series":
        if not p["series_id"]:
            return False
        await app.db.grant_entitlement(p["telegram_id"], "series", str(p["series_id"]))
    else:
        await app.db.grant_entitlement(p["telegram_id"], "package", p["package_code"].upper())
    return True


async def send_thanks(p) -> None:
    letter = (await app.db.get_setting(f"thanks:s:{p['series_id']}")) if p["series_id"] else ""
    letter = letter or await app.db.get_setting("thanks:default") or T.DEFAULT_THANKS
    member = await app.db.find_member(str(p["telegram_id"]))
    name = (member["first_name"] or member["username"] or "") if member else ""
    values = {"{name}": name, "{what}": payment_what(p), "{series}": p["series_title"] or "", "{package}": p["package_code"].upper()}

    def build() -> str:
        body = EMO.rich(letter)
        for key, value in values.items():
            body = body.replace(key, esc(value))
        return T.thanks_message(body)

    custom, plain = in_both(build)
    if p["series_id"]:
        row = await app.db.get_series(p["series_id"])
        rows = [[B("series", T.BTN_OPEN_SERIES, f"series:{p['series_id']}:c:0", style="primary")]]
        if row and row["channel_id"]:
            rows.append([B("lock", T.BTN_JOIN_PRIVATE, f"join:{p['series_id']}:c:0", style="success")])
    else:
        rows = [[B("catalog", T.BTN_CATALOG, "catalog:0", style="primary")]]
    await deliver([p["telegram_id"]], custom, plain, None, render(rows), render(rows, plain=True))


@router.callback_query(F.data.startswith("admin:payyes:"))
async def pay_approve(q: CallbackQuery):
    pid = int(q.data.split(":")[2])
    p = await app.db.get_payment(pid)
    if not p or p["status"] == "approved":
        return await q.answer("Already approved or not found", show_alert=True)
    if not await grant_for(p):
        return await q.answer("That series no longer exists, so access cannot be granted.", show_alert=True)
    await app.db.set_payment_status(pid, "approved", q.from_user.id, "")
    await app.db.audit(q.from_user.id, "payment_approved", code_of(pid), f"{payment_what(p)} {p['amount_mmk']}")
    await send_thanks(p)
    await open_payment(q, pid, "✅ Approved. Access granted and the customer was thanked.")
    await q.answer("Approved")


@router.callback_query(F.data.startswith("admin:payno:"))
async def pay_reject_start(q: CallbackQuery, state: FSMContext):
    pid = int(q.data.split(":")[2])
    await state.set_state(PayFlow.reject_reason)
    await state.update_data(pid=pid)
    await prompt(q, "Send the reason for rejecting (the customer will see it), or - to send no reason.", f"admin:pay:{pid}")
    await q.answer()


@router.message(StateFilter(PayFlow.reject_reason), F.text)
async def pay_reject(m: Message, state: FSMContext):
    pid = (await state.get_data()).get("pid")
    p = await app.db.get_payment(pid) if pid else None
    if not p:
        await state.clear()
        return await show(m, lambda: "This step has expired.", admin_back_rows())
    reason = "" if m.text.strip() == "-" else m.text.strip()[:400]
    await app.db.set_payment_status(pid, "rejected", m.from_user.id, reason)
    await app.db.audit(m.from_user.id, "payment_rejected", code_of(pid), reason)
    await state.clear()
    rows = ([[B("contact", T.BTN_CONTACT, url=CONTACT_URL, style="primary")]] if CONTACT_URL else [])
    custom, plain = in_both(lambda: T.rejected_message(code_of(pid), EMO.rich(reason) if reason else ""))
    await deliver([p["telegram_id"]], custom, plain, None, render(rows) if rows else None, render(rows, plain=True) if rows else None)
    await open_payment(m, pid, "✅ Rejected and the customer was told.")


@router.callback_query(F.data.startswith("admin:payask:"))
async def pay_ask_start(q: CallbackQuery, state: FSMContext):
    pid = int(q.data.split(":")[2])
    await state.set_state(PayFlow.ask_info)
    await state.update_data(pid=pid)
    await prompt(q, "Send your question for the customer (they can answer with text or a photo).", f"admin:pay:{pid}")
    await q.answer()


@router.message(StateFilter(PayFlow.ask_info), F.text)
async def pay_ask(m: Message, state: FSMContext):
    pid = (await state.get_data()).get("pid")
    p = await app.db.get_payment(pid) if pid else None
    if not p:
        await state.clear()
        return await show(m, lambda: "This step has expired.", admin_back_rows())
    question = m.text.strip()[:500]
    await app.db.set_payment_status(pid, "need_info", m.from_user.id, question)
    await app.db.audit(m.from_user.id, "payment_need_info", code_of(pid), question)
    await state.clear()
    rows = [[B("info", T.BTN_REPLY, f"buy:reply:{pid}", style="primary")]]
    custom, plain = in_both(lambda: T.need_info_message(code_of(pid), EMO.rich(question)))
    await deliver([p["telegram_id"]], custom, plain, None, render(rows), render(rows, plain=True))
    await open_payment(m, pid, "✅ Question sent. The payment waits for the customer's reply.")


# ---- buyer search -----------------------------------------------------------------
@router.callback_query(F.data == "admin:payq")
async def search_start(q: CallbackQuery, state: FSMContext):
    await state.set_state(PayFlow.search)
    await prompt(q, "Send a Telegram ID, an @username (or part of it), or a payment code like PAY-000012.", "admin:pay")
    await q.answer()


async def render_search(target, admin_id: int, page: int) -> None:
    query = SEARCH_Q.get(admin_id, "")
    page = max(0, page)
    items, total = await app.db.search_payments(query, page, PAGE)
    rows = [[B("receipt", f"{code_of(p['id'])} · {payment_what(p)} · {p['amount_mmk']:,} · {STATUS_EN.get(p['status'], p['status'])}",
               f"admin:pay:{p['id']}")] for p in items]
    nav = nav_row("admin:payqp", page, total)
    if nav:
        rows.append(nav)
    rows.append([B("back", "Back", "admin:pay")])
    text = f"{E('search')} <b>Search:</b> {esc(query)}\n{total} payment(s)" + ("" if total else " found.")
    await show(target, lambda: text, rows)


@router.message(StateFilter(PayFlow.search), F.text)
async def search_run(m: Message, state: FSMContext):
    SEARCH_Q[m.from_user.id] = m.text.strip()[:60]
    await state.clear()
    await render_search(m, m.from_user.id, 0)


@router.callback_query(F.data.startswith("admin:payqp:"))
async def search_page(q: CallbackQuery):
    await render_search(q, q.from_user.id, int(q.data.split(":")[2]))
    await q.answer()


# =========================== reports and Excel ===========================
def period_range(period: str, now: datetime | None = None) -> tuple[datetime, datetime, str]:
    """Start, end (UTC) and a label for a period, using Myanmar Time day and month boundaries."""
    now = (now or datetime.now(MMT)).astimezone(MMT)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    first_of_month = day.replace(day=1)
    if period == "today":
        start, end, label = day, day + timedelta(days=1), day.strftime("%d %b %Y")
    elif period == "yesterday":
        start, end, label = day - timedelta(days=1), day, (day - timedelta(days=1)).strftime("%d %b %Y")
    elif period == "month":
        start, end, label = first_of_month, (first_of_month + timedelta(days=32)).replace(day=1), first_of_month.strftime("%B %Y")
    elif period == "lastmonth":
        end = first_of_month
        start = (end - timedelta(days=1)).replace(day=1)
        label = start.strftime("%B %Y")
    else:
        start, end, label = datetime(2000, 1, 1, tzinfo=MMT), datetime(2100, 1, 1, tzinfo=MMT), "All time"
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc), label


def summarize(rows) -> dict:
    counts = {k: 0 for k in STATUS_EN}
    revenue, by_package = 0, {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        if r["status"] == "approved":
            revenue += r["amount_mmk"]
            n, total = by_package.get(r["package_code"].upper(), (0, 0))
            by_package[r["package_code"].upper()] = (n + 1, total + r["amount_mmk"])
    return {"counts": counts, "revenue": revenue, "by_package": by_package}


@router.callback_query(F.data == "admin:rpt")
async def report_hub(q: CallbackQuery):
    rows = [[B("calendar", "Today", "admin:rpt:today"), B("calendar", "Yesterday", "admin:rpt:yesterday")],
            [B("calendar", "This month", "admin:rpt:month"), B("calendar", "Last month", "admin:rpt:lastmonth")],
            [B("stats", "All time", "admin:rpt:all")], [B("back", "Back", "admin")]]
    await show(q, lambda: f"{E('stats')} <b>Sales reports</b>\nChoose a period (Myanmar Time). Approved sales count on the day "
                          "they were approved; other payments on the day they were submitted.", rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:rpt:"))
async def report_show(q: CallbackQuery):
    period = q.data.split(":")[2]
    start, end, label = period_range(period)
    s = summarize(await app.db.report_rows(start, end))
    pk = "\n".join(f"{code}: {n} sale(s) → {total:,} MMK" for code, (n, total) in sorted(s["by_package"].items())) or "no approved sales"
    c = s["counts"]
    text = (f"{E('stats')} <b>Report · {esc(label)}</b>\n\n"
            f"Approved: {c['approved']} · Revenue: <b>{s['revenue']:,} MMK</b>\n"
            f"Pending: {c['pending']} · Needs info: {c['need_info']} · Rejected: {c['rejected']}\n\n"
            f"<b>Approved sales by package</b>\n{pk}")
    rows = [[B("export", "Download Excel", f"admin:xl:{period}", style="primary")], [B("back", "Back", "admin:rpt")]]
    await show(q, lambda: text, rows)
    await q.answer()


def safe_cell(value):
    """Stop spreadsheet programs from running text that starts with = + - @ as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def build_workbook(rows, label: str, path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    s = summarize(rows)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Period", label])
    ws.append(["Approved sales", s["counts"]["approved"]])
    ws.append(["Revenue (MMK)", s["revenue"]])
    ws.append(["Pending", s["counts"]["pending"]])
    ws.append(["Needs info", s["counts"]["need_info"]])
    ws.append(["Rejected", s["counts"]["rejected"]])
    ws.append([])
    ws.append(["Package (approved)", "Sales", "Revenue (MMK)"])
    for cell in ws[8]:
        cell.font = Font(bold=True)
    for code, (n, total) in sorted(s["by_package"].items()):
        ws.append([code, n, total])
    ws.column_dimensions["A"].width = 26
    pay = wb.create_sheet("Payments")
    header = ["Code", "Submitted (MMT)", "Reviewed (MMT)", "Buyer ID", "Username", "For", "Kind", "Method", "Price (MMK)",
              "Paid (MMK)", "Reference", "Receipt date", "Status", "Warnings", "Note"]
    pay.append(header)
    for cell in pay[1]:
        cell.font = Font(bold=True)
    for r in rows:
        pay.append([safe_cell(v) for v in (
            code_of(r["id"]), when(r["created_at"]), when(r["reviewed_at"]), r["telegram_id"], r["username"] or "",
            payment_what(r), r["kind"], T.METHODS.get(r["method"], r["method"]), r["expected_mmk"], r["amount_mmk"],
            r["reference"], r["receipt_date"], STATUS_EN.get(r["status"], r["status"]), r["warnings"].replace("\n", "; "), r["note"])])
    for i, width in enumerate([12, 18, 18, 13, 18, 22, 9, 11, 12, 12, 20, 13, 12, 40, 30], start=1):
        pay.column_dimensions[pay.cell(row=1, column=i).column_letter].width = width
    wb.save(path)


@router.callback_query(F.data.startswith("admin:xl:"))
async def export_excel(q: CallbackQuery):
    period = q.data.split(":")[2]
    start, end, label = period_range(period)
    rows = await app.db.report_rows(start, end)
    path = Path(tempfile.gettempdir()) / f"asa_sales_{period}_{q.from_user.id}.xlsx"
    try:
        build_workbook(rows, label, path)
        await app.bot.send_document(q.from_user.id, FSInputFile(path), caption=f"Sales report · {label} · {len(rows)} payment(s)")
    finally:
        path.unlink(missing_ok=True)
    await app.db.audit(q.from_user.id, "excel_export", period, str(len(rows)))
    await q.answer("Excel sent")


# =========================== settings ===========================
@router.callback_query(F.data == "admin:set")
async def settings_hub(q: CallbackQuery):
    rows = [[B("pay", "Payment methods", "admin:setpm"), B("money", "Upgrade fee", "admin:setfee")],
            [B("sparkle", "Thank-you letter", "admin:setth"), B("channel", "Announcement history", "admin:bch")],
            [B("info", "Audit log", "admin:audit:0")], [B("back", "Back", "admin")]]
    await show(q, lambda: f"{E('settings')} <b>Settings</b>", rows)
    await q.answer()


@router.callback_query(F.data == "admin:setpm")
async def methods_list(q: CallbackQuery):
    rows = []
    for key, name in T.METHODS.items():
        done = bool(await app.db.get_setting(f"pay:{key}"))
        rows.append([B("ok" if done else "off", f"{name} · {'set' if done else 'not set'}", f"admin:setpmf:{key}", style="success" if done else None)])
    rows.append([B("back", "Back", "admin:set")])
    await show(q, lambda: f"{E('pay')} <b>Payment methods</b>\nCustomers only see the methods that are set. "
                          "Tap one to edit the account details they will see.", rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:setpmf:"))
async def method_edit(q: CallbackQuery, state: FSMContext):
    key = q.data.split(":")[2]
    if key not in T.METHODS:
        return await q.answer("Unknown method", show_alert=True)
    current = await app.db.get_setting(f"pay:{key}")
    await state.set_state(PayFlow.method_value)
    await state.update_data(key=key)
    await prompt(q, f"Send the {T.METHODS[key]} details customers will see (account name and number). "
                    f"Send - to remove this method.\n\nNow: {current or '(not set)'}", "admin:setpm")
    await q.answer()


@router.message(StateFilter(PayFlow.method_value), F.text)
async def method_save(m: Message, state: FSMContext):
    key = (await state.get_data()).get("key")
    if key not in T.METHODS:
        await state.clear()
        return await show(m, lambda: "This step has expired.", admin_back_rows())
    value = "" if m.text.strip() == "-" else m.text.strip()[:300]
    await app.db.set_setting(f"pay:{key}", value)
    await app.db.audit(m.from_user.id, "payment_method_changed", key, "removed" if not value else "updated")
    await state.clear()
    await show(m, lambda: f"✅ {T.METHODS[key]} " + ("removed." if not value else "saved."), [[B("back", "Back", "admin:setpm")]])


@router.callback_query(F.data == "admin:setfee")
async def fee_start(q: CallbackQuery, state: FSMContext):
    await state.set_state(PayFlow.fee_value)
    await prompt(q, f"Send the upgrade fee in MMK (customers pay the price difference plus this fee). Now: {await upgrade_fee():,}. "
                    f"Default: {UPGRADE_FEE_DEFAULT:,}.", "admin:set")
    await q.answer()


@router.message(StateFilter(PayFlow.fee_value), F.text)
async def fee_save(m: Message, state: FSMContext):
    digits = m.text.replace(",", "").strip()
    if not digits.isdigit():
        return await m.answer("Please send numbers only, for example 5000.")
    await app.db.set_setting("upgrade_fee", str(int(digits)))
    await app.db.audit(m.from_user.id, "upgrade_fee_changed", "", digits)
    await state.clear()
    await show(m, lambda: f"✅ Upgrade fee is now {int(digits):,} MMK.", [[B("back", "Back", "admin:set")]])


LETTER_HELP = ("You can use {name}, {what}, {series} and {package} inside the letter; they are replaced for each customer. "
               "Emoji become Premium emoji automatically. Send - to go back to the standard letter.")


@router.callback_query(F.data == "admin:setth")
async def letter_default(q: CallbackQuery, state: FSMContext):
    await state.set_state(PayFlow.text_value)
    await state.update_data(key="thanks:default", back="admin:set")
    await prompt(q, "Send the thank-you letter customers get after every approved purchase.\n" + LETTER_HELP, "admin:set")
    await q.answer()


@router.callback_query(F.data.startswith("admin:thx:"))
async def letter_series(q: CallbackQuery, state: FSMContext):
    sid = int(q.data.split(":")[2])
    row = await app.db.get_series(sid)
    if not row:
        return await q.answer("Series not found", show_alert=True)
    await state.set_state(PayFlow.text_value)
    await state.update_data(key=f"thanks:s:{sid}", back=f"admin:edit:{sid}")
    current = await app.db.get_setting(f"thanks:s:{sid}")
    await prompt(q, f"Send the thank-you letter for “{row['title']}” (used instead of the standard letter).\n{LETTER_HELP}\n\n"
                    f"Now: {current or '(standard letter)'}", f"admin:edit:{sid}")
    await q.answer()


@router.message(StateFilter(PayFlow.text_value), F.text)
async def letter_save(m: Message, state: FSMContext):
    data = await state.get_data()
    key, back = data.get("key"), data.get("back", "admin:set")
    if not key:
        await state.clear()
        return await show(m, lambda: "This step has expired.", admin_back_rows())
    value = "" if m.text.strip() == "-" else m.text.strip()[:1500]
    await app.db.set_setting(key, value)
    await app.db.audit(m.from_user.id, "thank_you_letter_changed", key, "")
    await state.clear()
    await show(m, lambda: "✅ Letter saved." if value else "✅ Back to the standard letter.", [[B("back", "Back", back)]])


@router.callback_query(F.data.startswith("admin:audit:"))
async def audit_log(q: CallbackQuery):
    page = max(0, int(q.data.split(":")[2]))
    items, total = await app.db.audit_page(page, 10)
    lines = [f"{when(r['created_at'])} · {r['actor_id']} · {esc(r['action'])} · {esc(r['target'])}" for r in items]
    rows = []
    nav = nav_row("admin:audit", page, total)
    if nav:
        rows.append(nav)
    rows.append([B("back", "Back", "admin:set")])
    text = f"{E('info')} <b>Audit log</b> · {total}\n\n" + ("\n".join(lines) if lines else "Nothing recorded yet.")
    await show(q, lambda: text, rows)
    await q.answer()


@router.callback_query(F.data == "admin:bch")
async def broadcast_history(q: CallbackQuery):
    items = await app.db.recent_broadcasts(10)
    lines = [f"{when(r['created_at'])} · {r['audience']} · ✅{r['sent']} ❌{r['failed']}\n   {esc((r['text'] or '(photo)')[:50])}" for r in items]
    text = f"{E('channel')} <b>Announcement history</b>\n\n" + ("\n".join(lines) if lines else "No announcements yet.")
    await show(q, lambda: text, [[B("back", "Back", "admin:set")]])
    await q.answer()


# =========================== private channel mapping ===========================
async def check_channel(chat_id: int) -> str | None:
    """None if the bot can create join-request links for this channel, otherwise what to fix."""
    try:
        chat = await app.bot.get_chat(chat_id)
        me = await app.bot.me()
        member = await app.bot.get_chat_member(chat_id, me.id)
    except Exception as exc:
        return f"Telegram could not read that channel ({exc}). Check the ID and add the bot to the channel."
    if str(getattr(chat, "type", "")) != "channel":
        return "That is not a channel."
    status = str(getattr(member.status, "value", member.status))
    if status == "creator" or (status == "administrator" and getattr(member, "can_invite_users", False)):
        return None
    return "Make the bot an administrator of that channel with the “Invite users” permission, then try again."


@router.callback_query(F.data.startswith("admin:chan:"))
async def channel_start(q: CallbackQuery, state: FSMContext):
    sid = int(q.data.split(":")[2])
    row = await app.db.get_series(sid)
    if not row:
        return await q.answer("Series not found", show_alert=True)
    await state.set_state(PayFlow.channel_value)
    await state.update_data(sid=sid)
    await prompt(q, f"Send the private channel ID for “{row['title']}” (it looks like -1001234567890). The bot must be an "
                    "administrator there with the “Invite users” permission. Send - to remove the channel.\n\n"
                    f"Now: {row['channel_id'] or '(none)'}", f"admin:edit:{sid}")
    await q.answer()


@router.message(StateFilter(PayFlow.channel_value), F.text)
async def channel_save(m: Message, state: FSMContext):
    sid = (await state.get_data()).get("sid")
    value = m.text.strip()
    if value == "-":
        chat_id = None
    else:
        try:
            chat_id = int(value)
        except ValueError:
            return await m.answer("Send the channel ID as a number, for example -1001234567890, or - to remove it.")
        problem = await check_channel(chat_id)
        if problem:
            return await m.answer(problem)
    await app.db.update_series(sid, "channel_id", chat_id)
    await app.db.audit(m.from_user.id, "series_channel_changed", str(sid), str(chat_id))
    await state.clear()
    from admin import open_edit
    await open_edit(m, sid, "✅ Private channel saved." if chat_id else "✅ Private channel removed.")


@router.message(StateFilter(PayFlow))
async def unexpected_input(m: Message):
    await m.answer("That is not what I was waiting for. Send the requested item, or tap Cancel on the message above.")
