"""Admin panel (English). Only users listed in ADMIN_IDS can reach these handlers."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import asyncpg
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message

from emoji import EMO
from ui import (AVAILABILITY_CODES, B, PAGE_SIZE, app, esc, show, show_home)

E = EMO.tag
router = Router(name="admin")

AV_EN = {"free": "Free", "basic": "Basic", "premium": "Premium", "vip": "VIP", "vvip": "VVIP", "updating": "Updating"}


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
    import_file = State()


def setup(admin_ids) -> Router:
    """Only admins reach this router; everyone else falls through to the customer handlers."""
    ids = list(admin_ids)
    router.message.filter(F.from_user.id.in_(ids))
    router.callback_query.filter(F.from_user.id.in_(ids))
    return router


# ---- small helpers -------------------------------------------------------
def t_admin() -> str:
    return f"{E('admin')} <b>Admin panel</b>"


def admin_rows() -> list[list[B]]:
    return [[B("catalog", "Manage series", "admin:series:0")],
            [B("add", "Add series", "admin:add")],
            [B("export", "Export database", "admin:export"), B("import", "Import database", "admin:import")],
            [B("home", "Home", "home")]]


async def prompt(target, text: str, back: str, extra: list[list[B]] | None = None) -> None:
    rows = (extra or []) + [[B("back", "Cancel", back)]]
    await show(target, lambda: text, rows)


async def open_edit(target, sid: int, notice: str = "") -> None:
    row = await app.db.get_series(sid)
    if not row:
        await show(target, lambda: "Series not found.", [[B("back", "Back", "admin:series:0")]])
        return

    def text() -> str:
        head = f"{notice}\n\n" if notice else ""
        return (f"{head}{E('edit')} <b>{esc(row['title'])}</b>\n\n"
                f"Availability: {AV_EN[row['availability']]}\n"
                f"Visible to users: {'Yes' if row['visible'] else 'No'}\n"
                f"Cover image: {'Yes' if row['cover_file_id'] else 'No'}\n"
                f"Sort order: {row['sort_order']}")

    rows = [
        [B("edit", "Edit title", f"admin:field:{sid}:title"), B("edit", "Edit description", f"admin:field:{sid}:description")],
        [B("series", "Availability", f"admin:av:{sid}"), B("series", "Change cover", f"admin:field:{sid}:cover_file_id")],
        [B("eye", "Hide from users" if row["visible"] else "Show to users", f"admin:toggle:{sid}"),
         B("up", "Sort order", f"admin:field:{sid}:sort_order")],
        [B("add", "Add season", f"admin:season:add:{sid}"), B("seasons", "Seasons", f"admin:season:list:{sid}")],
        [B("delete", "Delete series", f"admin:delete:{sid}")],
        [B("back", "Back", "admin:series:0")],
    ]
    await show(target, text, rows)


async def open_seasons(target, sid: int, notice: str = "") -> None:
    seasons = await app.db.seasons(sid)
    rows = [[B("seasons", s["season_name"], f"admin:season:view:{sid}:{s['id']}")] for s in seasons]
    rows.append([B("add", "Add season", f"admin:season:add:{sid}")])
    rows.append([B("back", "Back", f"admin:edit:{sid}")])
    head = f"{notice}\n\n" if notice else ""
    text = f"{head}{E('seasons')} <b>Seasons</b>\n" + ("Tap a season to edit, reorder or delete it." if seasons else "No seasons yet.")
    await show(target, lambda: text, rows)


async def open_season(target, sid: int, season_id: int, notice: str = "") -> None:
    seasons = await app.db.seasons(sid)
    ids = [s["id"] for s in seasons]
    if season_id not in ids:
        await open_seasons(target, sid, "Season not found.")
        return
    season = seasons[ids.index(season_id)]
    position = ids.index(season_id) + 1
    head = f"{notice}\n\n" if notice else ""

    def text() -> str:
        desc = EMO.rich(season["description"]) if season["description"] else "(no description)"
        return (f"{head}{E('seasons')} <b>{esc(season['season_name'])}</b>\n{desc}\n\n"
                f"Position {position} of {len(ids)}")

    rows = [[B("edit", "Edit", f"admin:season:edit:{sid}:{season_id}"), B("delete", "Delete", f"admin:season:del:{sid}:{season_id}")],
            [B("up", "Move up", f"admin:season:move:{sid}:{season_id}:up"), B("down", "Move down", f"admin:season:move:{sid}:{season_id}:down")],
            [B("back", "Back", f"admin:season:list:{sid}")]]
    await show(target, text, rows)


# ---- leaving a flow with a command --------------------------------------
@router.message(StateFilter(AdminFlow), Command("start", "help", "cancel"))
async def leave_flow(m: Message, state: FSMContext):
    await state.clear()
    await show_home(m)


@router.message(Command("admin"))
async def admin_cmd(m: Message, state: FSMContext):
    await state.clear()
    await show(m, t_admin, admin_rows())


@router.message(Command("emojis"))
async def emoji_preview(m: Message):
    """Shows the premium emoji set with numbers, and which emoji each button/heading uses."""
    if not EMO.enabled:
        await m.answer("Premium emoji are not active. Check EMOJI_SET, and that USE_CUSTOM_EMOJI is not false. "
                       "The bot logs the reason at startup.")
        return
    await m.answer(f"<b>Emoji set:</b> {esc(EMO.set_name)} · {len(EMO.ids)} emoji\n\n"
                   "<b>Currently used:</b>\n" + EMO.role_summary() +
                   "\n\nTo choose a different one, set EMOJI_MAP, for example: <code>home=12,search=7</code>")
    lines = EMO.preview_lines()
    try:
        for i in range(0, len(lines), 40):
            await m.answer("\n".join(lines[i:i + 40]))
    except TelegramBadRequest as exc:
        await m.answer(f"Telegram did not accept premium emoji in messages: {esc(str(exc))}\n"
                       "Make sure the account that owns this bot (in BotFather) has Telegram Premium.")


@router.callback_query(F.data == "admin")
async def admin_home(q: CallbackQuery):
    await show(q, t_admin, admin_rows())
    await q.answer()


# ---- series list / edit --------------------------------------------------
@router.callback_query(F.data.startswith("admin:series:"))
async def admin_series(q: CallbackQuery):
    page = int(q.data.split(":")[2])
    rows_db, total = await app.db.list_series(page, PAGE_SIZE, include_hidden=True)
    if page > 0 and not rows_db:
        page = 0
        rows_db, total = await app.db.list_series(0, PAGE_SIZE, include_hidden=True)
    rows = [[B("series", f"{r['title']} · {AV_EN[r['availability']]}" + ("" if r["visible"] else " · hidden"),
               f"admin:edit:{r['id']}")] for r in rows_db]
    pages = max(1, -(-total // PAGE_SIZE))
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(B("prev", "Prev", f"admin:series:{page - 1}"))
        nav.append(B("", f"{page + 1}/{pages}", "noop"))
        if page + 1 < pages:
            nav.append(B("next", "Next", f"admin:series:{page + 1}"))
        rows.append(nav)
    rows.append([B("add", "Add series", "admin:add")])
    rows.append([B("back", "Back", "admin")])
    await show(q, lambda: f"{E('catalog')} <b>Manage series</b> · {total} titles\nSelect a title:", rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:edit:"))
async def admin_edit(q: CallbackQuery):
    await open_edit(q, int(q.data.split(":")[2]))
    await q.answer()


PROMPTS = {
    "title": "Send the new title.",
    "description": "Send the new description (plain text; emoji become premium emoji automatically). Send - to clear it.",
    "cover_file_id": "Send a photo to use as the cover, or send - to remove the cover.",
    "sort_order": "Send a whole number. Lower numbers appear first.",
}


@router.callback_query(F.data.startswith("admin:field:"))
async def admin_field(q: CallbackQuery, state: FSMContext):
    _, _, sid, field = q.data.split(":")
    if field not in PROMPTS:
        return await q.answer("Unknown field", show_alert=True)
    await state.set_state(AdminFlow.edit_value)
    await state.update_data(sid=int(sid), field=field)
    await prompt(q, PROMPTS[field], f"admin:edit:{sid}")
    await q.answer()


@router.callback_query(F.data.startswith("admin:toggle:"))
async def admin_toggle(q: CallbackQuery):
    sid = int(q.data.split(":")[2])
    row = await app.db.get_series(sid)
    if not row:
        return await q.answer("Not found", show_alert=True)
    await app.db.update_series(sid, "visible", not row["visible"])
    await open_edit(q, sid, "✅ Updated.")
    await q.answer()


@router.callback_query(F.data.startswith("admin:av:"))
async def admin_availability(q: CallbackQuery):
    sid = int(q.data.split(":")[2])
    rows = [[B("series", AV_EN[code], f"admin:setav:{sid}:{code}")] for code in AVAILABILITY_CODES]
    rows.append([B("back", "Cancel", f"admin:edit:{sid}")])
    await show(q, lambda: "Choose the availability:", rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:setav:"))
async def admin_set_availability(q: CallbackQuery):
    _, _, sid, code = q.data.split(":")
    if code not in AVAILABILITY_CODES:
        return await q.answer("Unknown value", show_alert=True)
    await app.db.update_series(int(sid), "availability", code)
    await open_edit(q, int(sid), "✅ Availability updated.")
    await q.answer()


@router.message(StateFilter(AdminFlow.edit_value), F.text)
async def edit_text_value(m: Message, state: FSMContext):
    data = await state.get_data()
    sid, field = data.get("sid"), data.get("field")
    if sid is None or field not in PROMPTS:
        await state.clear()
        return await show(m, t_admin, admin_rows())
    value = m.text.strip()
    if field == "title":
        if not value:
            return await m.answer("The title cannot be empty. Send the new title.")
    elif field == "description":
        value = "" if value == "-" else value
    elif field == "cover_file_id":
        if value != "-":
            return await m.answer("Please send a photo, or send - to remove the cover.")
        value = None
    elif field == "sort_order":
        try:
            value = int(value)
        except ValueError:
            return await m.answer("Send a whole number, for example 10.")
    try:
        await app.db.update_series(sid, field, value)
    except asyncpg.UniqueViolationError:
        return await m.answer("A series with that title already exists. Send a different title.")
    await state.clear()
    await open_edit(m, sid, "✅ Series updated.")


@router.message(StateFilter(AdminFlow.edit_value), F.photo)
async def edit_cover_photo(m: Message, state: FSMContext):
    data = await state.get_data()
    if data.get("field") != "cover_file_id":
        return await m.answer("Please send text, not a photo.")
    await app.db.update_series(int(data["sid"]), "cover_file_id", m.photo[-1].file_id)
    await state.clear()
    await open_edit(m, int(data["sid"]), "✅ Cover image updated.")


# ---- add series ----------------------------------------------------------
@router.callback_query(F.data == "admin:add")
async def add_series(q: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFlow.new_title)
    await prompt(q, "Send the new series title.", "admin")
    await q.answer()


@router.message(StateFilter(AdminFlow.new_title), F.text)
async def add_title(m: Message, state: FSMContext):
    title = m.text.strip()
    if not title:
        return await m.answer("The title cannot be empty.")
    await state.update_data(title=title)
    await state.set_state(AdminFlow.new_description)
    await prompt(m, "Send a short description, or - to leave it blank.", "admin")


@router.message(StateFilter(AdminFlow.new_description), F.text)
async def add_desc(m: Message, state: FSMContext):
    await state.update_data(description="" if m.text.strip() == "-" else m.text.strip())
    await state.set_state(AdminFlow.new_availability)
    rows = [[B("series", AV_EN[code], f"admin:newav:{code}")] for code in AVAILABILITY_CODES]
    rows.append([B("back", "Cancel", "admin")])
    await show(m, lambda: "Choose the availability:", rows)


@router.callback_query(F.data.startswith("admin:newav:"))
async def add_availability(q: CallbackQuery, state: FSMContext):
    code = q.data.split(":")[2]
    if code not in AVAILABILITY_CODES or await state.get_state() != AdminFlow.new_availability.state:
        return await q.answer("This step has expired. Please start again.", show_alert=True)
    await state.update_data(availability=code)
    await state.set_state(AdminFlow.new_cover)
    await prompt(q, "Send a cover photo, or tap Skip.", "admin", extra=[[B("next", "Skip cover", "admin:newskip")]])
    await q.answer()


async def finish_add(target, state: FSMContext, cover: str | None) -> None:
    data = await state.get_data()
    if not {"title", "description", "availability"} <= data.keys():
        await state.clear()
        return await show(target, lambda: "This step has expired. Please start again.", admin_rows())
    try:
        result = await app.db.create_series(data["title"], data["description"], data["availability"], cover)
    except asyncpg.UniqueViolationError:
        await state.clear()
        return await show(target, lambda: "A series with that title already exists.", admin_rows())
    await state.clear()
    await open_edit(target, result["id"], "✅ Series added.")


@router.message(StateFilter(AdminFlow.new_cover), F.photo)
async def add_cover(m: Message, state: FSMContext):
    await finish_add(m, state, m.photo[-1].file_id)


@router.message(StateFilter(AdminFlow.new_cover), F.text)
async def add_cover_text(m: Message, state: FSMContext):
    if m.text.strip() != "-":
        return await m.answer("Send a photo, or tap Skip.")
    await finish_add(m, state, None)


@router.callback_query(F.data == "admin:newskip")
async def add_cover_skip(q: CallbackQuery, state: FSMContext):
    if await state.get_state() != AdminFlow.new_cover.state:
        return await q.answer("This step has expired. Please start again.", show_alert=True)
    await finish_add(q, state, None)
    await q.answer()


# ---- seasons -------------------------------------------------------------
@router.callback_query(F.data.startswith("admin:season:add:"))
async def season_add(q: CallbackQuery, state: FSMContext):
    sid = int(q.data.split(":")[3])
    await state.set_state(AdminFlow.season_name)
    await state.update_data(sid=sid)
    await prompt(q, "Send the season label, for example: Season 1 or Special Episodes.", f"admin:edit:{sid}")
    await q.answer()


@router.message(StateFilter(AdminFlow.season_name), F.text)
async def season_name(m: Message, state: FSMContext):
    name = m.text.strip()
    if not name:
        return await m.answer("The season label cannot be empty.")
    data = await state.get_data()
    await state.update_data(season_name=name)
    await state.set_state(AdminFlow.season_description)
    await prompt(m, "Send the season description, or - for none.", f"admin:edit:{data['sid']}")


@router.message(StateFilter(AdminFlow.season_description), F.text)
async def season_desc(m: Message, state: FSMContext):
    data = await state.get_data()
    await app.db.add_season(data["sid"], data["season_name"], "" if m.text.strip() == "-" else m.text.strip())
    await state.clear()
    await open_seasons(m, data["sid"], "✅ Season saved.")


@router.callback_query(F.data.startswith("admin:season:list:"))
async def season_list(q: CallbackQuery):
    await open_seasons(q, int(q.data.split(":")[3]))
    await q.answer()


@router.callback_query(F.data.startswith("admin:season:view:"))
async def season_view(q: CallbackQuery):
    _, _, _, sid, season_id = q.data.split(":")
    await open_season(q, int(sid), int(season_id))
    await q.answer()


@router.callback_query(F.data.startswith("admin:season:edit:"))
async def season_edit_start(q: CallbackQuery, state: FSMContext):
    _, _, _, sid, season_id = q.data.split(":")
    season = next((x for x in await app.db.seasons(int(sid)) if x["id"] == int(season_id)), None)
    if not season:
        return await q.answer("Season not found", show_alert=True)
    await state.update_data(sid=int(sid), season_id=int(season_id),
                            season_name=season["season_name"], season_description=season["description"])
    await state.set_state(AdminFlow.season_edit_name)
    await prompt(q, f"Current name: {season['season_name']}\nSend the new name, or - to keep it.",
                 f"admin:season:view:{sid}:{season_id}")
    await q.answer()


@router.message(StateFilter(AdminFlow.season_edit_name), F.text)
async def season_edit_name(m: Message, state: FSMContext):
    data = await state.get_data()
    if m.text.strip() != "-" and m.text.strip():
        await state.update_data(season_name=m.text.strip())
    await state.set_state(AdminFlow.season_edit_description)
    await prompt(m, f"Current description: {data.get('season_description') or '(empty)'}\n"
                    "Send the new description, - to keep it, or /clear to remove it.",
                 f"admin:season:view:{data['sid']}:{data['season_id']}")


@router.message(StateFilter(AdminFlow.season_edit_description), F.text)
async def season_edit_desc(m: Message, state: FSMContext):
    data = await state.get_data()
    value = m.text.strip()
    description = "" if value == "/clear" else (data.get("season_description", "") if value == "-" else value)
    try:
        await app.db.update_season(data["season_id"], data["season_name"], description)
    except asyncpg.UniqueViolationError:
        return await m.answer("Another season in this series already has that name. Send the description again, "
                              "then use a different name next time.")
    await state.clear()
    await open_season(m, data["sid"], data["season_id"], "✅ Season updated.")


@router.callback_query(F.data.startswith("admin:season:move:"))
async def season_move(q: CallbackQuery):
    _, _, _, sid, season_id, direction = q.data.split(":")
    await app.db.move_season(int(season_id), direction)
    await open_season(q, int(sid), int(season_id), "✅ Order updated.")
    await q.answer()


@router.callback_query(F.data.startswith("admin:season:del:"))
async def season_delete_ask(q: CallbackQuery):
    _, _, _, sid, season_id = q.data.split(":")
    rows = [[B("delete", "Yes, delete", f"admin:season:delok:{sid}:{season_id}"),
             B("back", "Cancel", f"admin:season:view:{sid}:{season_id}")]]
    await show(q, lambda: f"{E('warn')} Delete this season? This cannot be undone.", rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:season:delok:"))
async def season_delete(q: CallbackQuery):
    _, _, _, sid, season_id = q.data.split(":")
    await app.db.remove_season(int(season_id))
    await open_seasons(q, int(sid), "✅ Season removed.")
    await q.answer()


# ---- delete series -------------------------------------------------------
@router.callback_query(F.data.startswith("admin:delete:"))
async def delete_ask(q: CallbackQuery):
    sid = int(q.data.split(":")[2])
    rows = [[B("delete", "Yes, delete", f"admin:deleteconfirm:{sid}"), B("back", "Cancel", f"admin:edit:{sid}")]]
    await show(q, lambda: f"{E('warn')} Delete this series and all its seasons? This cannot be undone.", rows)
    await q.answer()


@router.callback_query(F.data.startswith("admin:deleteconfirm:"))
async def delete_confirm(q: CallbackQuery):
    await app.db.delete_series(int(q.data.split(":")[2]))
    await show(q, lambda: f"{E('ok')} Series deleted.", admin_rows())
    await q.answer("Series deleted")


# ---- export / import -----------------------------------------------------
@router.callback_query(F.data == "admin:export")
async def export_db(q: CallbackQuery):
    data = await app.db.export_data()
    path = Path(tempfile.gettempdir()) / f"asa_catalog_backup_{q.from_user.id}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        await app.bot.send_document(q.from_user.id, FSInputFile(path),
                                    caption="Database export: members, catalog, seasons, purchases and entitlements.")
    finally:
        path.unlink(missing_ok=True)
    await q.answer("Export ready")


@router.callback_query(F.data == "admin:import")
async def import_prompt(q: CallbackQuery, state: FSMContext):
    await state.set_state(AdminFlow.import_file)
    await prompt(q, "Upload a JSON backup exported by this bot. Records are merged; existing member IDs are kept.", "admin")
    await q.answer()


@router.message(StateFilter(AdminFlow.import_file), F.document)
async def import_file(m: Message, state: FSMContext):
    if not (m.document.file_name or "").lower().endswith(".json"):
        return await m.answer("Please upload a .json backup file.")
    if (m.document.file_size or 0) > 15 * 1024 * 1024:
        return await m.answer("That file is too large (limit 15 MB).")
    tmp = Path(tempfile.gettempdir()) / f"asa_import_{m.from_user.id}.json"
    try:
        file = await app.bot.get_file(m.document.file_id)
        await app.bot.download_file(file.file_path, destination=tmp)
        counts = await app.db.import_data(json.loads(tmp.read_text(encoding="utf-8")))
        text = "✅ Import complete (records merged):\n" + "\n".join(f"{k}: {v}" for k, v in counts.items())
    except Exception as exc:
        text = f"Import failed; nothing was changed.\nDetails: {esc(str(exc))}"
    finally:
        tmp.unlink(missing_ok=True)
        await state.clear()
    await show(m, lambda: text, admin_rows())


# ---- anything else while a step is waiting -------------------------------
@router.message(StateFilter(AdminFlow))
async def unexpected_input(m: Message):
    await m.answer("That is not what I was waiting for. Send the requested item, or tap Cancel on the message above.")

