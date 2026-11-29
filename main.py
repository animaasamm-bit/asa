from __future__ import annotations
import asyncio, json, logging, os, tempfile
from pathlib import Path
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile
from aiogram.exceptions import TelegramBadRequest
from db import Database

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("asa_catalog")
TOKEN = os.getenv("BOT_TOKEN", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")
CHANNEL_ID = os.getenv("CHANNEL_ID", "@Animationbyasa")
CHANNEL_URL = os.getenv("CHANNEL_URL", "https://t.me/Animationbyasa")
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
PAGE_SIZE = 6
WELCOME_IMAGE_PATH = Path(os.getenv("WELCOME_IMAGE_PATH", str(Path(__file__).with_name("file_00000000fce88207828570e564df940b.png"))))
BACKUP_DIR = Path(os.getenv("BACKUP_DIR", "/app/data/backups"))
BACKUP_RETENTION = max(1, int(os.getenv("BACKUP_RETENTION", "7")))
AVAILABILITY = {"free":"အခမဲ့", "basic":"BASIC", "premium":"PREMIUM", "vip":"VIP", "vvip":"VVIP", "updating":"အချက်အလက် ပြင်ဆင်နေဆဲ"}

class AdminFlow(StatesGroup):
    new_title = State(); new_description = State(); new_availability = State(); new_cover = State()
    edit_value = State(); season_name = State(); season_description = State(); season_edit_name = State(); season_edit_description = State(); delete_confirm = State()


def is_admin(uid: int) -> bool: return uid in ADMIN_IDS

def home_kb(admin: bool = False):
    rows = [[InlineKeyboardButton(text="📚 စီးရီးများ ကြည့်ရန်", callback_data="catalog:0")],
            [InlineKeyboardButton(text="🔎 စီးရီး ရှာရန်", callback_data="search")],
            [InlineKeyboardButton(text="📦 အဖွဲ့ဝင် ပက်ကေ့ချ်များ", callback_data="packages")],
            [InlineKeyboardButton(text="👤 ကျွန်ုပ်၏ အကောင့်", callback_data="account")]]
    if admin: rows.append([InlineKeyboardButton(text="🛠 စီမံခန့်ခွဲသူ စာမျက်နှာ", callback_data="admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def gate_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📢 ချန်နယ်သို့ ဝင်ရန်", url=CHANNEL_URL)], [InlineKeyboardButton(text="✅ ဝင်ပြီးပါပြီ — စစ်ဆေးရန်", callback_data="verify")]])

def catalog_kb(rows, page: int, total: int, admin: bool = False):
    buttons = [[InlineKeyboardButton(text=f"{r['title']} · {AVAILABILITY.get(r['availability'],'အချက်အလက် ပြင်ဆင်နေဆဲ')}", callback_data=f"series:{r['id']}:{page}")] for r in rows]
    nav=[]
    if page > 0: nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"catalog:{page-1}"))
    if (page+1)*PAGE_SIZE < total: nav.append(InlineKeyboardButton(text="➡️", callback_data=f"catalog:{page+1}"))
    if nav: buttons.append(nav)
    buttons.append([InlineKeyboardButton(text="🏠 ပင်မစာမျက်နှာ", callback_data="home")])
    if admin: buttons.append([InlineKeyboardButton(text="🛠 စာရင်း စီမံရန်", callback_data="admin:series:0")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def series_actions(sid: int, page: int, admin: bool = False):
    rows = [[InlineKeyboardButton(text="⬅️ စီးရီးစာရင်းသို့ ပြန်ရန်", callback_data=f"catalog:{page}")]]
    if admin: rows.insert(0,[InlineKeyboardButton(text="✏️ ဤစီးရီးကို ပြင်ဆင်ရန်", callback_data=f"admin:edit:{sid}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

async def member_ok(bot: Bot, db: Database, uid: int) -> bool:
    try:
        m = await bot.get_chat_member(CHANNEL_ID, uid)
        ok = m.status in {"member", "administrator", "creator"} or (m.status == "restricted" and getattr(m, "is_member", False))
    except Exception as exc:
        log.warning("Membership check failed for %s: %s", uid, exc)
        return False
    await db.set_verified(uid, ok)
    return ok

async def ensure_access(event: Message | CallbackQuery, bot: Bot, db: Database) -> bool:
    user = event.from_user
    await db.upsert_member(user)
    if is_admin(user.id): return True
    if await member_ok(bot, db, user.id): return True
    msg = "စီးရီးစာရင်းကို ကြည့်ရှုနိုင်ရန် ကျွန်ုပ်တို့၏ Telegram ချန်နယ်သို့ အရင်ဝင်ရောက်ပါ။ ထို့နောက် “ဝင်ပြီးပါပြီ — စစ်ဆေးရန်” ကို နှိပ်ပါ။"
    if isinstance(event, CallbackQuery):
        await event.answer("ချန်နယ်သို့ အရင်ဝင်ရောက်ပေးပါ။", show_alert=True)
        await event.message.answer(msg, reply_markup=gate_kb())
    else: await event.answer(msg, reply_markup=gate_kb())
    return False

async def send_home(target: Message | CallbackQuery, admin: bool):
    text = "🎬 <b>Animation by asa</b>\nကြည့်ရှုနိုင်သော စီးရီးများကို ရှာဖွေလိုက်ပါ။"
    if isinstance(target, CallbackQuery):
        await target.message.edit_text(text, reply_markup=home_kb(admin))
        await target.answer()
    else: await target.answer(text, reply_markup=home_kb(admin))


async def send_welcome(message: Message, admin: bool):
    """Send the premium welcome artwork when available, otherwise use text."""
    caption = (
        "✦ <b>ANIMATION BY ASA</b> ✦\\n"
        "သင်နှစ်သက်သော Animation စီးရီးများကို တစ်နေရာတည်းတွင် ရှာဖွေကြည့်ရှုလိုက်ပါ။\\n\\n"
        "အောက်ပါ မီနူးမှ စတင်ရွေးချယ်နိုင်ပါသည်။"
    )
    if WELCOME_IMAGE_PATH.is_file():
        try:
            await message.answer_photo(
                FSInputFile(WELCOME_IMAGE_PATH),
                caption=caption,
                reply_markup=home_kb(admin),
            )
            return
        except (TelegramBadRequest, OSError):
            log.exception("Could not send welcome image; falling back to text")
    await message.answer(caption, reply_markup=home_kb(admin))

async def automatic_backup_loop(db: Database):
    """Write a daily portable JSON backup to the configured persistent volume."""
    while True:
        try:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            payload = await db.export_data()
            stamp = __import__("datetime").datetime.now().strftime("%Y%m%d_%H%M%S")
            target = BACKUP_DIR / f"asa_catalog_backup_{stamp}.json"
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            backups = sorted(BACKUP_DIR.glob("asa_catalog_backup_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in backups[BACKUP_RETENTION:]: old.unlink(missing_ok=True)
            log.info("Automatic database backup saved: %s", target)
        except Exception:
            log.exception("Automatic database backup failed")
        await asyncio.sleep(24 * 60 * 60)

async def main():
    if not TOKEN or not DATABASE_URL:
        raise RuntimeError("BOT_TOKEN and DATABASE_URL must be configured in environment variables")
    db = Database(DATABASE_URL); await db.connect()
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()

    @dp.message(Command("start"))
    async def start(m: Message):
        await db.upsert_member(m.from_user)
        if await ensure_access(m, bot, db): await send_welcome(m, is_admin(m.from_user.id))

    @dp.message(Command("help"))
    async def help_cmd(m: Message):
        await m.answer("/start — ပင်မစာမျက်နှာ ဖွင့်ရန်\n/help — အကူအညီ\n/admin — စီမံခန့်ခွဲသူ စာမျက်နှာ (စီမံခန့်ခွဲသူများသာ)")

    @dp.message(Command("admin"))
    async def admin_cmd(m: Message):
        if not is_admin(m.from_user.id): return await m.answer("ဝင်ရောက်ခွင့် မရှိပါ။")
        await m.answer("🛠 <b>စီမံခန့်ခွဲသူ စာမျက်နှာ</b>", reply_markup=admin_kb())

    def admin_kb():
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📚 စီးရီး စီမံရန်", callback_data="admin:series:0")],
            [InlineKeyboardButton(text="➕ စီးရီး အသစ်ထည့်ရန်", callback_data="admin:add")],
            [InlineKeyboardButton(text="📤 ဒေတာဘေ့စ် ထုတ်ယူရန်", callback_data="admin:export")],
            [InlineKeyboardButton(text="📥 ဒေတာဘေ့စ် ထည့်သွင်းရန်", callback_data="admin:import")],
            [InlineKeyboardButton(text="🏠 ပင်မစာမျက်နှာ", callback_data="home")]])

    @dp.callback_query(F.data == "verify")
    async def verify(q: CallbackQuery):
        await db.upsert_member(q.from_user)
        if await member_ok(bot, db, q.from_user.id):
            await q.answer("ချန်နယ်အဖွဲ့ဝင်ဖြစ်ကြောင်း အတည်ပြုပြီးပါပြီ။")
            await send_home(q, is_admin(q.from_user.id))
        else: await q.answer("ချန်နယ်သို့ ဝင်ရောက်ထားကြောင်း မတွေ့ရှိပါ။ ချန်နယ်သို့ ဝင်ပြီး ထပ်မံစစ်ဆေးပါ။", show_alert=True)

    @dp.callback_query(F.data == "home")
    async def home(q: CallbackQuery):
        if await ensure_access(q, bot, db): await send_home(q, is_admin(q.from_user.id))

    @dp.callback_query(F.data.startswith("catalog:"))
    async def catalog(q: CallbackQuery):
        if not await ensure_access(q, bot, db): return
        page=int(q.data.split(":")[1]); rows,total=await db.list_series(page,PAGE_SIZE)
        await q.message.edit_text(f"📚 <b>စီးရီးစာရင်း</b> · စုစုပေါင်း {total} ခု\nကြည့်ရှုလိုသော စီးရီးကို ရွေးချယ်ပါ။ ✦", reply_markup=catalog_kb(rows,page,total,is_admin(q.from_user.id)))
        await q.answer()

    @dp.callback_query(F.data.startswith("series:"))
    async def show_series(q: CallbackQuery):
        if not await ensure_access(q, bot, db): return
        _,sid,page=q.data.split(":"); row=await db.get_series(int(sid))
        if not row or (not row['visible'] and not is_admin(q.from_user.id)): return await q.answer("ဤစီးရီးကို လတ်တလော ကြည့်ရှု၍ မရသေးပါ။",show_alert=True)
        seasons=await db.seasons(int(sid)); season_text="\n".join(f"• {s['season_name']}" + (f" — {s['description']}" if s['description'] else "") for s in seasons) or "စာရင်း မထည့်ရသေးပါ။"
        desc=row['description'] or "ဖော်ပြချက်ကို ပြင်ဆင်နေဆဲ ဖြစ်ပါသည်။"
        text=f"🎬 <b>{row['title']}</b>\n\n{desc}\n\n<b>အခြေအနေ:</b> {AVAILABILITY[row['availability']]}\n<b>📚 Season များ:</b>\n{season_text}"
        kb=series_actions(int(sid),int(page),is_admin(q.from_user.id))
        if row['cover_file_id']:
            try: await q.message.answer_photo(row['cover_file_id'],caption=text,reply_markup=kb)
            except TelegramBadRequest: await q.message.answer(text,reply_markup=kb)
        else: await q.message.answer(text,reply_markup=kb)
        await q.answer()

    @dp.callback_query(F.data == "packages")
    async def packages(q: CallbackQuery):
        if not await ensure_access(q,bot,db): return
        await q.message.edit_text("📦 <b>တစ်သက်တာ အသုံးပြုခွင့် ပက်ကေ့ချ်များ</b>\n\nBASIC — 6,000 MMK · မိမိရွေးချယ်ထားသော စီးရီးတစ်ခု\nPREMIUM — 15,000 MMK · Premium စီးရီးများကို အသုံးပြုခွင့်\nVIP — 25,000 MMK · Premium + Family Guy Season 23 + BoJack Horseman Season အားလုံး\nVVIP — 35,000 MMK · လက်ရှိနှင့် နောင်ထပ်တိုးမည့် အခပေးစီးရီးများ\n\nဝယ်ယူမှုအတွက် ချန်နယ်စီမံခန့်ခွဲသူထံ ဆက်သွယ်ပါ။",reply_markup=home_kb(is_admin(q.from_user.id)))
        await q.answer()

    @dp.callback_query(F.data == "account")
    async def account(q: CallbackQuery):
        if not await ensure_access(q,bot,db): return
        member=await db.member(q.from_user.id)
        async with db._pool().acquire() as c:
            purchases=await c.fetch("SELECT package_code,amount_mmk,status,created_at FROM purchases WHERE telegram_id=$1 ORDER BY created_at DESC LIMIT 10",q.from_user.id)
            ents=await c.fetch("SELECT entitlement_type,entitlement_key FROM entitlements WHERE telegram_id=$1 AND revoked_at IS NULL",q.from_user.id)
        ptext="\n".join(f"• {p['package_code']} — {p['amount_mmk']:,} MMK ({p['status']})" for p in purchases) or "ဝယ်ယူမှု မှတ်တမ်း မရှိသေးပါ။"
        etext="\n".join(f"• {e['entitlement_type']}: {e['entitlement_key']}" for e in ents) or "အသုံးပြုခွင့် မှတ်တမ်း မရှိသေးပါ။"
        await q.message.edit_text(f"👤 <b>သင့်အကောင့်</b>\nID: <code>{q.from_user.id}</code>\nစတင်ဝင်ရောက်သည့်နေ့: {member['joined_at']:%Y-%m-%d}\nချန်နယ်အဖွဲ့ဝင်ဖြစ်ကြောင်း အတည်ပြုပြီးပြီလား: {'ဟုတ်ကဲ့' if member['channel_verified'] else 'မဟုတ်သေးပါ'}\n\n<b>ဝယ်ယူမှုများ</b>\n{ptext}\n\n<b>အသုံးပြုခွင့်များ</b>\n{etext}",reply_markup=home_kb(is_admin(q.from_user.id)))
        await q.answer()

    @dp.callback_query(F.data == "search")
    async def search_start(q: CallbackQuery, state: FSMContext):
        if not await ensure_access(q,bot,db): return
        await state.set_state(AdminFlow.edit_value)
        await state.update_data(action="customer_search")
        await q.message.answer("ရှာဖွေလိုသော စီးရီးအမည် သို့မဟုတ် အမည်၏ တစ်စိတ်တစ်ပိုင်းကို ပေးပို့ပါ။")
        await q.answer()

    @dp.message(StateFilter(AdminFlow.edit_value), F.text)
    async def handle_text_input(m: Message, state: FSMContext):
        data=await state.get_data(); action=data.get("action")
        if action == "customer_search":
            await state.clear(); rows,total=await db.list_series(0,PAGE_SIZE,m.text.strip())
            if not rows: return await m.answer("ကိုက်ညီသော စီးရီး မတွေ့ရှိပါ။")
            await m.answer(f"ရှာဖွေမှုရလဒ် ({total} ခု တွေ့ရှိပြီး ပထမဆုံး {len(rows)} ခုကို ပြသထားသည်):",reply_markup=catalog_kb(rows,0,len(rows),is_admin(m.from_user.id)))
            return
        if not is_admin(m.from_user.id): await state.clear(); return
        sid=int(data.get("sid",0)); field=data.get("field")
        value=m.text.strip()
        if field == "availability" and value.lower() not in AVAILABILITY: return await m.answer("အောက်ပါ code များထဲမှ တစ်ခုကို အသုံးပြုပါ: free, basic, premium, vip, vvip, updating")
        if field == "visible": value=value.lower() in {"yes","y","true","1","show","publish"}
        if field == "cover_file_id": value=None if value == "-" else value
        if field == "sort_order":
            try: value=int(value)
            except ValueError: return await m.answer("ကိန်းပြည့်တစ်ခု ပေးပို့ပါ။")
        await db.update_series(sid,field,value); await state.clear()
        await m.answer("✅ စီးရီးအချက်အလက် ပြင်ဆင်ပြီးပါပြီ။",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📚 စီးရီး စီမံရန်",callback_data=f"admin:edit:{sid}")],[InlineKeyboardButton(text="🛠️ စီမံခန့်ခွဲသူ စာမျက်နှာ",callback_data="admin")]]))

    @dp.callback_query(F.data == "admin")
    async def admin_home(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        await q.message.edit_text("🛠 <b>စီမံခန့်ခွဲသူ စာမျက်နှာ</b>",reply_markup=admin_kb()); await q.answer()

    @dp.callback_query(F.data.startswith("admin:series:"))
    async def admin_series(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        page=int(q.data.split(":")[2]); rows,total=await db.list_series(page,PAGE_SIZE,include_hidden=True)
        buttons=[[InlineKeyboardButton(text=f"{r['title']} · {AVAILABILITY.get(r['availability'],'အချက်အလက် ပြင်ဆင်နေဆဲ')}",callback_data=f"admin:edit:{r['id']}")] for r in rows]
        nav=[]
        if page>0: nav.append(InlineKeyboardButton(text="⬅️",callback_data=f"admin:series:{page-1}"))
        if (page+1)*PAGE_SIZE<total: nav.append(InlineKeyboardButton(text="➡️",callback_data=f"admin:series:{page+1}"))
        if nav: buttons.append(nav)
        buttons.append([InlineKeyboardButton(text="➕ စီးရီး အသစ်ထည့်ရန်",callback_data="admin:add")])
        buttons.append([InlineKeyboardButton(text="⬅️ စီမံခန့်ခွဲသူ စာမျက်နှာ",callback_data="admin")])
        await q.message.edit_text(f"🛠 <b>စီးရီးစာရင်း စီမံရန်</b> · စုစုပေါင်း {total} ခု\nပြင်ဆင်လိုသော စီးရီးကို ရွေးချယ်ပါ။",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)); await q.answer()

    @dp.callback_query(F.data.startswith("admin:edit:"))
    async def admin_edit(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[2]); r=await db.get_series(sid)
        if not r: return await q.answer("မတွေ့ရှိပါ။",show_alert=True)
        kb=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✏️ အမည် ပြင်ရန်",callback_data=f"admin:field:{sid}:title"),InlineKeyboardButton(text="📝 ဖော်ပြချက် ပြင်ရန်",callback_data=f"admin:field:{sid}:description")],
            [InlineKeyboardButton(text="🏷️ အသုံးပြုခွင့် ပြောင်းရန်",callback_data=f"admin:field:{sid}:availability"),InlineKeyboardButton(text="🖼️ မျက်နှာဖုံးပုံ ပြောင်းရန်",callback_data=f"admin:field:{sid}:cover_file_id")],
            [InlineKeyboardButton(text="👁️ ပြသရန် / ဖျောက်ရန်",callback_data=f"admin:field:{sid}:visible"),InlineKeyboardButton(text="↕️ အစီအစဉ် သတ်မှတ်ရန်",callback_data=f"admin:field:{sid}:sort_order")],
            [InlineKeyboardButton(text="➕ Season အသစ်ထည့်ရန်",callback_data=f"admin:season:add:{sid}"),InlineKeyboardButton(text="📋 Season များ",callback_data=f"admin:season:list:{sid}")],
            [InlineKeyboardButton(text="🗑 စီးရီး ဖျက်ရန်",callback_data=f"admin:delete:{sid}")],
            [InlineKeyboardButton(text="⬅️ နောက်သို့",callback_data="admin:series:0")]])
        await q.message.edit_text(f"<b>{r['title']}</b>\nအသုံးပြုနိုင်မှု: {AVAILABILITY[r['availability']]}\nပြသထားမှု: {r['visible']}\n\nပြင်ဆင်လိုသည့် အချက်ကို ရွေးချယ်ပါ။",reply_markup=kb); await q.answer()

    @dp.callback_query(F.data.startswith("admin:field:"))
    async def admin_field(q: CallbackQuery,state: FSMContext):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        _,_,sid,field=q.data.split(":"); await state.set_state(AdminFlow.edit_value); await state.update_data(action="edit",sid=int(sid),field=field)
        prompt={"title":"စီးရီးအမည်အသစ်ကို ပေးပို့ပါ။","description":"ဖော်ပြချက်အသစ်ကို ပေးပို့ပါ။ ဖျက်လိုပါက - ကို ပေးပို့ပါ။","availability":"အခြေအနေ code ကို ပေးပို့ပါ: free, basic, premium, vip, vvip သို့မဟုတ် updating။","cover_file_id":"မျက်နှာဖုံးပုံအဖြစ် အသုံးပြုမည့် Telegram ဓာတ်ပုံကို ပေးပို့ပါ။ ဖယ်ရှားလိုပါက - ကို ပေးပို့ပါ။","visible":"ပြသရန် yes၊ ဖျောက်ရန် no ဟု ပေးပို့ပါ။","sort_order":"အစီအစဉ်နံပါတ်ကို ပေးပို့ပါ။ နံပါတ်ငယ်လေ အပေါ်တွင် ပေါ်လေ ဖြစ်သည်။"}[field]
        await q.message.answer(prompt); await q.answer()

    @dp.message(StateFilter(AdminFlow.edit_value), F.photo)
    async def admin_cover_upload(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        data=await state.get_data()
        if data.get("field") != "cover_file_id": return
        await db.update_series(int(data["sid"]),"cover_file_id",m.photo[-1].file_id); await state.clear(); await m.answer("✅ မျက်နှာဖုံးပုံ ပြင်ဆင်ပြီးပါပြီ။")

    @dp.callback_query(F.data == "admin:add")
    async def add_series(q: CallbackQuery,state: FSMContext):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        await state.set_state(AdminFlow.new_title); await q.message.answer("စီးရီးအသစ်၏ အမည်ကို ပေးပို့ပါ။"); await q.answer()

    @dp.message(StateFilter(AdminFlow.new_title))
    async def add_title(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        await state.update_data(title=m.text.strip()); await state.set_state(AdminFlow.new_description); await m.answer("စီးရီးအကြောင်း အကျဉ်းချုပ်ကို ပေးပို့ပါ။ မထည့်လိုပါက - ကို ပေးပို့ပါ။")

    @dp.message(StateFilter(AdminFlow.new_description))
    async def add_desc(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        await state.update_data(description="" if m.text.strip()=="-" else m.text.strip()); await state.set_state(AdminFlow.new_availability)
        await m.answer("အသုံးပြုနိုင်မှု code ကို သတ်မှတ်ပါ: free, basic, premium, vip, vvip သို့မဟုတ် updating။")

    @dp.message(StateFilter(AdminFlow.new_availability))
    async def add_avail(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        v=m.text.strip().lower()
        if v not in AVAILABILITY: return await m.answer("မမှန်ကန်သော code ဖြစ်သည်။ free, basic, premium, vip, vvip သို့မဟုတ် updating ကို အသုံးပြုပါ။")
        await state.update_data(availability=v); await state.set_state(AdminFlow.new_cover); await m.answer("မျက်နှာဖုံးဓာတ်ပုံ ပေးပို့ပါ။ မထည့်လိုပါက - ကို ပေးပို့ပါ။")

    @dp.message(StateFilter(AdminFlow.new_cover), F.photo)
    async def add_cover(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        data=await state.get_data()
        try: result=await db.create_series(data["title"],data["description"],data["availability"],m.photo[-1].file_id)
        except Exception as e: await state.clear(); return await m.answer(f"စီးရီး ထည့်၍ မရပါ: {e}")
        await state.clear(); await m.answer(f"✅ စီးရီးအသစ် ထည့်ပြီးပါပြီ #{result['id']} — {data['title']}",reply_markup=admin_kb())

    @dp.message(StateFilter(AdminFlow.new_cover))
    async def add_cover_skip(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        if m.text.strip() != "-": return await m.answer("ဓာတ်ပုံ ပေးပို့ပါ။ မထည့်လိုပါက - ကို ပေးပို့ပါ။")
        data=await state.get_data()
        try: result=await db.create_series(data["title"],data["description"],data["availability"],None)
        except Exception as e: await state.clear(); return await m.answer(f"စီးရီး ထည့်၍ မရပါ: {e}")
        await state.clear(); await m.answer(f"✅ စီးရီးအသစ် ထည့်ပြီးပါပြီ #{result['id']} — {data['title']}",reply_markup=admin_kb())

    @dp.callback_query(F.data.startswith("admin:season:add:"))
    async def season_add(q: CallbackQuery,state: FSMContext):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[3]); await state.set_state(AdminFlow.season_name); await state.update_data(sid=sid)
        await q.message.answer("Season အမည်ကို ပေးပို့ပါ။ ဥပမာ Season 1 သို့မဟုတ် Special Episodes။"); await q.answer()

    @dp.message(StateFilter(AdminFlow.season_name))
    async def season_name(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        await state.update_data(season_name=m.text.strip()); await state.set_state(AdminFlow.season_description); await m.answer("Season အကြောင်း ဖော်ပြချက်ကို ပေးပို့ပါ။ မထည့်လိုပါက - ကို ပေးပို့ပါ။")

    @dp.message(StateFilter(AdminFlow.season_description))
    async def season_desc(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        d=await state.get_data(); await db.add_season(d["sid"],d["season_name"],"" if m.text.strip()=="-" else m.text.strip()); await state.clear()
        await m.answer("✅ Season သိမ်းဆည်းပြီးပါပြီ။",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📚 စီးရီး စီမံရန်",callback_data=f"admin:edit:{d['sid']}")]]))

    @dp.callback_query(F.data.startswith("admin:season:list:"))
    async def season_list(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[3]); rows=await db.seasons(sid)
        buttons=[]
        for index, r in enumerate(rows):
            buttons.append([InlineKeyboardButton(text=f"✏️ {r['season_name']}",callback_data=f"admin:season:edit:{sid}:{r['id']}"),InlineKeyboardButton(text="⬆️",callback_data=f"admin:season:move:{sid}:{r['id']}:up"),InlineKeyboardButton(text="⬇️",callback_data=f"admin:season:move:{sid}:{r['id']}:down"),InlineKeyboardButton(text="🗑",callback_data=f"admin:season:del:{sid}:{r['id']}")])
        buttons.append([InlineKeyboardButton(text="⬅️ နောက်သို့",callback_data=f"admin:edit:{sid}")])
        await q.message.edit_text("Season များကို ပြင်ဆင်ခြင်း၊ အစီအစဉ်ပြောင်းခြင်း သို့မဟုတ် ဖျက်ခြင်း ပြုလုပ်နိုင်သည်။",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)); await q.answer()

    @dp.callback_query(F.data.startswith("admin:season:edit:"))
    async def season_edit_start(q: CallbackQuery,state: FSMContext):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        _,_,_,sid,season_id=q.data.split(":")
        rows=await db.seasons(int(sid)); season=next((x for x in rows if x["id"]==int(season_id)),None)
        if not season: return await q.answer("Season မတွေ့ရှိပါ။",show_alert=True)
        await state.update_data(sid=int(sid),season_id=int(season_id),season_name=season["season_name"],season_description=season["description"])
        await state.set_state(AdminFlow.season_edit_name)
        await q.message.answer(f"လက်ရှိအမည်: {season['season_name']}\nအမည်အသစ်ကို ပေးပို့ပါ။ မပြောင်းလိုပါက - ကို ပေးပို့ပါ။")
        await q.answer()

    @dp.message(StateFilter(AdminFlow.season_edit_name), F.text)
    async def season_edit_name(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        d=await state.get_data()
        if m.text.strip()!="-": await state.update_data(season_name=m.text.strip())
        await state.set_state(AdminFlow.season_edit_description)
        await m.answer(f"လက်ရှိဖော်ပြချက်: {d.get('season_description') or '(မရှိပါ)'}\nဖော်ပြချက်အသစ်ကို ပေးပို့ပါ။ မပြောင်းလိုပါက -၊ ဖျက်လိုပါက /clear ကို ပေးပို့ပါ။")

    @dp.message(StateFilter(AdminFlow.season_edit_description), F.text)
    async def season_edit_desc(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        d=await state.get_data(); value=m.text.strip()
        description="" if value=="/clear" else (d.get("season_description","") if value=="-" else value)
        await db.update_season(d["season_id"],d["season_name"],description); await state.clear()
        await m.answer("✅ Season အချက်အလက် ပြင်ဆင်ပြီးပါပြီ။",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📋 Season များ စီမံရန်",callback_data=f"admin:season:list:{d['sid']}")]]))

    @dp.callback_query(F.data.startswith("admin:season:move:"))
    async def season_move(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        _,_,_,sid,season_id,direction=q.data.split(":")
        await db.move_season(int(season_id),direction)
        rows=await db.seasons(int(sid)); buttons=[]
        for r in rows:
            buttons.append([InlineKeyboardButton(text=f"✏️ {r['season_name']}",callback_data=f"admin:season:edit:{sid}:{r['id']}"),InlineKeyboardButton(text="⬆️",callback_data=f"admin:season:move:{sid}:{r['id']}:up"),InlineKeyboardButton(text="⬇️",callback_data=f"admin:season:move:{sid}:{r['id']}:down"),InlineKeyboardButton(text="🗑",callback_data=f"admin:season:del:{sid}:{r['id']}")])
        buttons.append([InlineKeyboardButton(text="⬅️ နောက်သို့",callback_data=f"admin:edit:{sid}")])
        await q.message.edit_text("Season များကို ပြင်ဆင်ခြင်း၊ အစီအစဉ်ပြောင်းခြင်း သို့မဟုတ် ဖျက်ခြင်း ပြုလုပ်နိုင်သည်။",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)); await q.answer("အစီအစဉ် ပြောင်းလဲပြီးပါပြီ။")

    @dp.callback_query(F.data.startswith("admin:season:del:"))
    async def season_delete(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        _,_,_,sid,season_id=q.data.split(":"); await db.remove_season(int(season_id)); await q.answer("Season ကို ဖယ်ရှားပြီးပါပြီ။")
        rows=await db.seasons(int(sid)); buttons=[]
        for r in rows:
            buttons.append([InlineKeyboardButton(text=f"✏️ {r['season_name']}",callback_data=f"admin:season:edit:{sid}:{r['id']}"),InlineKeyboardButton(text="⬆️",callback_data=f"admin:season:move:{sid}:{r['id']}:up"),InlineKeyboardButton(text="⬇️",callback_data=f"admin:season:move:{sid}:{r['id']}:down"),InlineKeyboardButton(text="🗑",callback_data=f"admin:season:del:{sid}:{r['id']}")])
        buttons.append([InlineKeyboardButton(text="⬅️ နောက်သို့",callback_data=f"admin:edit:{sid}")])
        await q.message.edit_text("Season များကို ပြင်ဆင်ခြင်း၊ အစီအစဉ်ပြောင်းခြင်း သို့မဟုတ် ဖျက်ခြင်း ပြုလုပ်နိုင်သည်။",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

    @dp.callback_query(F.data.startswith("admin:delete:"))
    async def delete_ask(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[2]); await q.message.edit_text("ဤစီးရီးနှင့် ၎င်း၏ Season စာရင်းကို ဖျက်မည်လား။ ဖျက်ပြီးပါက ပြန်လည်ရယူ၍ မရနိုင်ပါ။",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🗑️ ဖျက်ရန် အတည်ပြုပါ",callback_data=f"admin:deleteconfirm:{sid}"),InlineKeyboardButton(text="↩️ မလုပ်တော့ပါ",callback_data=f"admin:edit:{sid}")]])); await q.answer()

    @dp.callback_query(F.data.startswith("admin:deleteconfirm:"))
    async def delete_confirm(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[2]); await db.delete_series(sid); await q.answer("စီးရီးကို ဖျက်ပြီးပါပြီ။")
        await q.message.edit_text("စီးရီးကို ဖျက်ပြီးပါပြီ။.",reply_markup=admin_kb())

    @dp.callback_query(F.data == "admin:export")
    async def export_db(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        data=await db.export_data(); path=Path(tempfile.gettempdir())/f"asa_catalog_backup_{q.from_user.id}.json"
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
        await q.message.answer_document(FSInputFile(path),caption="ဒေတာဘေ့စ် မိတ္တူ: အဖွဲ့ဝင်များ၊ စီးရီးစာရင်း၊ Season များ၊ ဝယ်ယူမှုများနှင့် အသုံးပြုခွင့်များ။")
        path.unlink(missing_ok=True); await q.answer("ဒေတာဘေ့စ် မိတ္တူ ထုတ်ယူပြီးပါပြီ။")

    @dp.callback_query(F.data == "admin:import")
    async def import_prompt(q: CallbackQuery,state: FSMContext):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        await state.update_data(awaiting_import=True); await q.message.answer("ဤ bot မှ ထုတ်ယူထားသော JSON backup ဖိုင်ကို တင်ပေးပါ။ ရှိပြီးသား အဖွဲ့ဝင် ID များကို ထိန်းသိမ်းထားပြီး မှတ်တမ်းများကို ပေါင်းစည်းမည်။"); await q.answer()

    @dp.message(F.document)
    async def import_file(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        d=await state.get_data()
        if not d.get("awaiting_import"): return
        if not (m.document.file_name or "").lower().endswith(".json"): return await m.answer(".json backup ဖိုင်ကို တင်ပေးပါ။")
        file=await bot.get_file(m.document.file_id); tmp=Path(tempfile.gettempdir())/f"asa_import_{m.from_user.id}.json"
        await bot.download_file(file.file_path,destination=tmp)
        try:
            payload=json.loads(tmp.read_text(encoding="utf-8")); counts=await db.import_data(payload)
            await m.answer("✅ ဒေတာ ထည့်သွင်းပြီးပါပြီ (မှတ်တမ်းများ ပေါင်းစည်းထားသည်):\n"+"\n".join(f"{k}: {v}" for k,v in counts.items()))
        except Exception as e: await m.answer(f"ဒေတာ ထည့်သွင်းမှု မအောင်မြင်ပါ။ ပြောင်းလဲမှုများကို မူလအခြေအနေသို့ ပြန်ထားပါသည်။ အသေးစိတ်: {e}")
        finally: tmp.unlink(missing_ok=True); await state.clear()

    @dp.message()
    async def fallback(m: Message):
        await db.upsert_member(m.from_user)
        if await ensure_access(m,bot,db): await m.answer("အောက်ပါခလုတ်များကို အသုံးပြုပြီး စီးရီးစာရင်းကို ကြည့်ရှုနိုင်ပါသည်။",reply_markup=home_kb(is_admin(m.from_user.id)))

    backup_task = asyncio.create_task(automatic_backup_loop(db))
    try:
        log.info("Catalog bot starting; admins=%s",len(ADMIN_IDS))
        await dp.start_polling(bot)
    finally:
        backup_task.cancel()
        try: await backup_task
        except asyncio.CancelledError: pass
        await bot.session.close(); await db.close()

if __name__ == "__main__": asyncio.run(main())
