from __future__ import annotations
import asyncio, json, logging, os, tempfile, html, re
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
BACKUP_DIR = Path(os.getenv("BACKUP_DIR", "/app/data/backups"))
BACKUP_RETENTION = max(1, int(os.getenv("BACKUP_RETENTION", "7")))
WELCOME_IMAGE_PATH = Path(os.getenv("WELCOME_IMAGE_PATH", "file_00000000fce88207828570e564df940b.png"))
AVAILABILITY = {"free":"အခမဲ့", "basic":"BASIC", "premium":"PREMIUM", "vip":"VIP", "vvip":"VVIP", "updating":"အချက်အလက် ပြင်ဆင်နေဆဲ"}

# Telegram custom emoji IDs from a published Telegram Premium emoji catalog.
# The unicode fallback remains visible on clients that cannot render custom emoji.
CUSTOM_EMOJI = {
    "home": ("5807868868886009920", "🏠"),
    "catalog": ("5258328383183396223", "📖"),
    "search": ("5260341314095947411", "🔍"),
    "package": ("5807465992363710697", "💎"),
    "account": ("5258362837411045098", "👤"),
    "admin": ("5258420634785947640", "⚙️"),
    "success": ("5920052658743283381", "✅"),
    "premium": ("5874948844935974490", "⭐️"),
    "vip": ("5874948844935974490", "⭐️"),
    "warning": ("5258474669769497337", "⚠️"),
    "back": ("5877536313623711363", "⬅️"),
    "file": ("5258477770735885832", "📄"),
    "trash": ("5258130763148172425", "🗑"),
    "edit": ("5839380464116175529", "✏️"),
}

def em(name: str) -> str:
    emoji_id, fallback = CUSTOM_EMOJI[name]
    return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'

def esc(value) -> str:
    return html.escape(str(value or ""), quote=False)

# Emoji characters are removed from ordinary labels. Premium icons are supplied
# separately through Telegram's custom-emoji entity/button-icon fields.
_EMOJI_RE = re.compile(
    "[\U0001F1E0-\U0001FAFF\U00002600-\U000027BF\U00002300-\U000023FF]"
)

def strip_regular_emoji(value: str) -> str:
    value = _EMOJI_RE.sub("", value)
    return re.sub(r"\s{2,}", " ", value).strip()

def section(title: str, icon: str = "catalog") -> str:
    return f"{em(icon)} <b>{title}</b>\n<code>━━━━━━━━━━━━━━━━━━</code>"

def format_description(value: str | None) -> str:
    """Keep admin-entered descriptions readable without italic styling."""
    raw = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", raw) if part.strip()]
    if not paragraphs:
        return "ဖော်ပြချက်ကို မကြာမီ ထည့်သွင်းပေးပါမည်။"
    return "\n\n".join(esc(part).replace("\n", "\n") for part in paragraphs)

async def load_custom_emoji_pack(bot: Bot) -> None:
    """Load exact IDs from the user's selected Telegram custom-emoji pack."""
    try:
        sticker_set = await bot.get_sticker_set(name="tgmacicons")
        pack_ids = {}
        for sticker in sticker_set.stickers:
            fallback = getattr(sticker, "emoji", None)
            custom_id = getattr(sticker, "custom_emoji_id", None)
            if fallback and custom_id:
                pack_ids.setdefault(fallback, str(custom_id))
        matched = 0
        for key, (old_id, fallback) in list(CUSTOM_EMOJI.items()):
            if fallback in pack_ids:
                CUSTOM_EMOJI[key] = (pack_ids[fallback], fallback)
                matched += 1
        log.info("Loaded %s matching custom emoji IDs from tgmacicons", matched)
    except Exception as exc:
        # Keep the published fallback IDs so the bot can still start if Telegram
        # does not expose this pack to the bot account.
        log.warning("Could not load tgmacicons pack; using fallback emoji IDs: %s", exc)

BUTTON_CUSTOM_EMOJI = os.getenv("BUTTON_CUSTOM_EMOJI", "true").lower() in {"1", "true", "yes", "on"}

def make_button(*, text: str, **kwargs):
    """Build clean text buttons with a separate Telegram Premium custom icon."""
    callback = str(kwargs.get("callback_data", ""))
    clean_label = strip_regular_emoji(text)
    if not clean_label:
        clean_label = "ယခင်" if callback.startswith("catalog:") and callback.endswith(":-1") else "နောက်"
    if callback == "search": key = "search"
    elif callback == "packages": key = "package"
    elif callback == "account": key = "account"
    elif callback == "home": key = "home"
    elif callback.startswith("catalog:") or callback.startswith("series:"): key = "catalog"
    elif callback == "verify" or "အတည်ပြု" in clean_label: key = "success"
    elif callback.startswith("admin:delete") or "ဖျက်ရန်" in clean_label: key = "trash"
    elif callback.startswith("admin:edit") or callback.startswith("admin:field") or "ပြင်ရန်" in clean_label: key = "edit"
    elif callback.startswith("admin:") or "စီမံ" in clean_label: key = "admin"
    elif "ပြန်" in clean_label or clean_label in {"ယခင်", "နောက်"}: key = "back"
    elif callback == "admin:export" or callback == "admin:import": key = "file"
    elif kwargs.get("url"): key = "catalog"
    else: key = "catalog"
    if BUTTON_CUSTOM_EMOJI:
        kwargs["icon_custom_emoji_id"] = CUSTOM_EMOJI[key][0]
    return InlineKeyboardButton(text=clean_label, **kwargs)


class AdminFlow(StatesGroup):
    new_title = State(); new_description = State(); new_availability = State(); new_cover = State()
    edit_value = State(); season_name = State(); season_description = State(); season_edit_name = State(); season_edit_description = State(); delete_confirm = State()


def is_admin(uid: int) -> bool: return uid in ADMIN_IDS

def home_kb(admin: bool = False):
    rows = [[make_button(text=" စီးရီးကတ်တလောက်", callback_data="catalog:0")],
            [make_button(text=" စီးရီးရှာဖွေရန်", callback_data="search")],
            [make_button(text=" အဖွဲ့ဝင်ပက်ကေ့ချ်များ", callback_data="packages")],
            [make_button(text=" ကျွန်ုပ်၏အကောင့်", callback_data="account")]]
    if admin: rows.append([make_button(text="️ စီမံခန့်ခွဲသူ", callback_data="admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def gate_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[make_button(text=" ချန်နယ်သို့ ဝင်ရန်", url=CHANNEL_URL)], [make_button(text=" ဝင်ပြီးပါပြီ — စစ်ဆေးရန်", callback_data="verify")]])

def catalog_kb(rows, page: int, total: int, admin: bool = False):
    buttons = [[make_button(text=f"{r['title']} · {AVAILABILITY.get(r['availability'],'အချက်အလက် ပြင်ဆင်နေဆဲ')}", callback_data=f"series:{r['id']}:{page}")] for r in rows]
    nav=[]
    if page > 0: nav.append(make_button(text="ယခင်", callback_data=f"catalog:{page-1}"))
    if (page+1)*PAGE_SIZE < total: nav.append(make_button(text="နောက်", callback_data=f"catalog:{page+1}"))
    if nav: buttons.append(nav)
    buttons.append([make_button(text=" ပင်မစာမျက်နှာ", callback_data="home")])
    if admin: buttons.append([make_button(text=" စာရင်း စီမံရန်", callback_data="admin:series:0")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def series_actions(sid: int, page: int, admin: bool = False):
    rows = [[make_button(text="⬅️ စီးရီးစာရင်းသို့ ပြန်ရန်", callback_data=f"catalog:{page}")]]
    if admin: rows.insert(0,[make_button(text="️ ဤစီးရီးကို ပြင်ဆင်ရန်", callback_data=f"admin:edit:{sid}")])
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
    msg = (
        f"{em('warning')} <b>ချန်နယ်အဖွဲ့ဝင်ဖြစ်ရန် လိုအပ်ပါသည်</b>\n\n"
        f"<a href=\"{CHANNEL_URL}\">Animation by asa Telegram ချန်နယ်</a> သို့ ဝင်ရောက်ပါ။\n"
        "ဝင်ရောက်ပြီးပါက <b>ဝင်ပြီးပါပြီ — စစ်ဆေးရန်</b> ကို နှိပ်ပါ။"
    )
    if isinstance(event, CallbackQuery):
        await event.answer("ချန်နယ်သို့ အရင်ဝင်ရောက်ပေးပါ။", show_alert=True)
        await event.message.answer(msg, reply_markup=gate_kb())
    else: await event.answer(msg, reply_markup=gate_kb())
    return False

def welcome_text() -> str:
    return (
        f"{em('premium')} <b>ＡＮＩＭＡＴＩＯＮ ＢＹ ＡＳＡ</b>\n"
        "<code>━━━━━━━━━━━━━━━━━━</code>\n"
        "Animation series များကို စနစ်တကျ ရှာဖွေကြည့်ရှုနိုင်သော သီးသန့်ကတ်တလောက်နေရာ ဖြစ်ပါသည်။\n\n"
        f"{section('စီးရီးကတ်တလောက်', 'catalog')}\n"
        "စီးရီးအမည်၊ အကြောင်းအရာအကျဉ်းနှင့် ရရှိနိုင်သော Season များကို တစ်နေရာတည်းတွင် ကြည့်ရှုနိုင်ပါသည်။\n\n"
        f"{section('အဖွဲ့ဝင်အသုံးပြုခွင့်', 'package')}\n"
        "သင့်အကောင့်တွင် အတည်ပြုထားသော ပက်ကေ့ချ်အလိုက် စီးရီးများကို အသုံးပြုနိုင်ပါသည်။\n\n"
        "<b>စတင်ရန် အောက်ပါမီနူးမှ ရွေးချယ်ပါ။</b>\n"
        "<code>━━━━━━━━━━━━━━━━━━</code>"
    )


async def send_home(target: Message | CallbackQuery, admin: bool):
    text = welcome_text()
    markup = home_kb(admin)
    if isinstance(target, CallbackQuery):
        try:
            await target.message.edit_text(text, reply_markup=markup)
        except TelegramBadRequest as exc:
            if "message is not modified" not in str(exc).lower():
                await target.message.answer(text, reply_markup=markup)
        await target.answer()
        return
    if WELCOME_IMAGE_PATH.is_file():
        try:
            await target.answer_photo(FSInputFile(WELCOME_IMAGE_PATH))
        except TelegramBadRequest:
            log.exception("Welcome image could not be sent; falling back to text-only welcome")
    await target.answer(text, reply_markup=markup)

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
    await load_custom_emoji_pack(bot)
    dp = Dispatcher()

    @dp.message(Command("start"))
    async def start(m: Message):
        await db.upsert_member(m.from_user)
        if await ensure_access(m, bot, db): await send_home(m, is_admin(m.from_user.id))

    @dp.message(Command("help"))
    async def help_cmd(m: Message):
        await m.answer(
            f"{em('file')} <b>ASA Catalog — အကူအညီ</b>\n\n"
            "/start — ပင်မစာမျက်နှာသို့ ပြန်သွားရန်\n"
            "/help — ဤအကူအညီစာမျက်နှာကို ဖွင့်ရန်\n"
            "/admin — စီမံခန့်ခွဲသူမီနူး (ခွင့်ပြုထားသူများသာ)\n\n"
            "စီးရီးများကို ကြည့်ရှုရန် ပင်မမီနူးရှိ <b>စီးရီးကတ်တလောက်</b> ကို ရွေးချယ်ပါ။"
        )

    @dp.message(Command("admin"))
    async def admin_cmd(m: Message):
        if not is_admin(m.from_user.id): return await m.answer("ဝင်ရောက်ခွင့် မရှိပါ။")
        await m.answer(f"{em('admin')} <b>စီမံခန့်ခွဲသူမီနူး</b>", reply_markup=admin_kb())

    def admin_kb():
        return InlineKeyboardMarkup(inline_keyboard=[
            [make_button(text=" စီးရီး စီမံရန်", callback_data="admin:series:0")],
            [make_button(text=" စီးရီး အသစ်ထည့်ရန်", callback_data="admin:add")],
            [make_button(text=" ဒေတာဘေ့စ် ထုတ်ယူရန်", callback_data="admin:export")],
            [make_button(text=" ဒေတာဘေ့စ် ထည့်သွင်းရန်", callback_data="admin:import")],
            [make_button(text=" ပင်မစာမျက်နှာ", callback_data="home")]])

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
        await q.message.edit_text(
            f"{em('catalog')} <b>စီးရီးကတ်တလောက်</b>\n"
            f"စုစုပေါင်း <b>{total}</b> ခု\n\n"
            "အသေးစိတ်ကြည့်ရှုလိုသော စီးရီးကို အောက်တွင် ရွေးချယ်ပါ။",
            reply_markup=catalog_kb(rows,page,total,is_admin(q.from_user.id))
        )
        await q.answer()

    @dp.callback_query(F.data.startswith("series:"))
    async def show_series(q: CallbackQuery):
        if not await ensure_access(q, bot, db): return
        _,sid,page=q.data.split(":"); row=await db.get_series(int(sid))
        if not row or (not row['visible'] and not is_admin(q.from_user.id)): return await q.answer("ဤစီးရီးကို လတ်တလော ကြည့်ရှု၍ မရသေးပါ။",show_alert=True)
        seasons=await db.seasons(int(sid))
        season_text="\n".join(
            f"— <b>{esc(season['season_name'])}</b>" + (f"\n{format_description(season['description'])}" if season['description'] else "")
            for season in seasons
        ) or "Season အချက်အလက် မထည့်ရသေးပါ။"
        desc=format_description(row['description'])
        text=(f"{section(esc(row['title']), 'catalog')}\n\n{desc}\n\n"
              f"{section('ရရှိနိုင်မှု', 'premium')}\n{AVAILABILITY.get(row['availability'], AVAILABILITY['updating'])}\n\n"
              f"{section('Season များ', 'file')}\n{season_text}")
        kb=series_actions(int(sid),int(page),is_admin(q.from_user.id))
        if row['cover_file_id']:
            try: await q.message.answer_photo(row['cover_file_id'],caption=text,reply_markup=kb)
            except TelegramBadRequest: await q.message.answer(text,reply_markup=kb)
        else: await q.message.answer(text,reply_markup=kb)
        await q.answer()

    @dp.callback_query(F.data == "packages")
    async def packages(q: CallbackQuery):
        if not await ensure_access(q,bot,db): return
        package_text = (
            f"{section('အဖွဲ့ဝင်ပက်ကေ့ချ်များ', 'package')}\n"
            "<b>တစ်ကြိမ်ပေးချေမှု · တစ်သက်တာအသုံးပြုခွင့်</b>\n"
            "သက်တမ်းကုန်ဆုံးခြင်းနှင့် လစဉ်သက်တမ်းတိုးခြင်း မရှိပါ။\n\n"
            f"{section('BASIC — 6,000 MMK', 'catalog')}\n"
            "ရွေးချယ်ထားသော စီးရီးတစ်ခုကိုသာ အသုံးပြုခွင့်ရရှိမည်။\n\n"
            f"{section('PREMIUM — 15,000 MMK', 'premium')}\n"
            "PREMIUM အဆင့်သတ်မှတ်ထားသော စီးရီးများကို အသုံးပြုခွင့်ရရှိမည်။\n\n"
            f"{section('VIP — 25,000 MMK', 'vip')}\n"
            "PREMIUM အခွင့်အရေးများအပြင် Family Guy Season 23 နှင့် BoJack Horseman Season အားလုံး ပါဝင်သည်။\n\n"
            f"{section('VVIP — 35,000 MMK', 'success')}\n"
            "လက်ရှိ အခပေးစီးရီးများနှင့် အနာဂတ်တွင် ထပ်မံထည့်သွင်းမည့် အခပေးစီးရီးများကို အသုံးပြုခွင့်ရရှိမည်။\n\n"
            f"{section('ပက်ကေ့ချ်အဆင့်မြှင့်တင်ခြင်း', 'edit')}\n"
            "PREMIUM မှ VIP သို့၊ VIP မှ VVIP သို့ အဆင့်မြှင့်ရာတွင် တစ်ဆင့်လျှင် 15,000 MMK ကျသင့်သည်။ BASIC ပက်ကေ့ချ်ကို အဆင့်မြှင့်၍ မရပါ။\n\n"
            "ဝယ်ယူရန် သို့မဟုတ် အသေးစိတ်မေးမြန်းရန် ချန်နယ်စီမံခန့်ခွဲသူထံ ဆက်သွယ်ပါ။"
        )
        await q.message.edit_text(package_text,reply_markup=home_kb(is_admin(q.from_user.id)))
        await q.answer()

    @dp.callback_query(F.data == "account")
    async def account(q: CallbackQuery):
        if not await ensure_access(q,bot,db): return
        member=await db.member(q.from_user.id)
        async with db._pool().acquire() as c:
            purchases=await c.fetch("SELECT package_code,amount_mmk,status,created_at FROM purchases WHERE telegram_id=$1 ORDER BY created_at DESC LIMIT 10",q.from_user.id)
            ents=await c.fetch("SELECT entitlement_type,entitlement_key FROM entitlements WHERE telegram_id=$1 AND revoked_at IS NULL",q.from_user.id)
        ptext="\n".join(
            f"• <b>{esc(p['package_code'])}</b> — {p['amount_mmk']:,} MMK · {esc(p['status'])}"
            for p in purchases
        ) or "ဝယ်ယူမှုမှတ်တမ်း မရှိသေးပါ။"
        etext="\n".join(
            f"• {esc(e['entitlement_type'])} — {esc(e['entitlement_key'])}"
            for e in ents
        ) or "အသုံးပြုခွင့်မှတ်တမ်း မရှိသေးပါ။"
        joined = member['joined_at'].strftime('%d %b %Y') if member and member['joined_at'] else '—'
        verified = 'အတည်ပြုပြီး' if member and member['channel_verified'] else 'အတည်မပြုရသေးပါ'
        account_text=(
            f"{em('account')} <b>ကျွန်ုပ်၏အကောင့်</b>\n\n"
            f"<b>Telegram ID</b>\n<code>{q.from_user.id}</code>\n"
            f"<b>စတင်ဝင်ရောက်သည့်နေ့</b>\n{joined}\n"
            f"<b>ချန်နယ်အခြေအနေ</b>\n{verified}\n\n"
            f"{em('file')} <b>ဝယ်ယူမှုမှတ်တမ်း</b>\n{ptext}\n\n"
            f"{em('success')} <b>အသုံးပြုခွင့်များ</b>\n{etext}"
        )
        await q.message.edit_text(account_text,reply_markup=home_kb(is_admin(q.from_user.id)))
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
        await m.answer(f"{em('success')} <b>စီးရီးအချက်အလက် ပြင်ဆင်ပြီးပါပြီ။</b>",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[make_button(text="စီးရီး စီမံရန်",callback_data=f"admin:edit:{sid}")],[make_button(text="စီမံခန့်ခွဲသူ စာမျက်နှာ",callback_data="admin")]]))

    @dp.callback_query(F.data == "admin")
    async def admin_home(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        await q.message.edit_text(f"{em('admin')} <b>စီမံခန့်ခွဲသူမီနူး</b>",reply_markup=admin_kb()); await q.answer()

    @dp.callback_query(F.data.startswith("admin:series:"))
    async def admin_series(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        page=int(q.data.split(":")[2]); rows,total=await db.list_series(page,PAGE_SIZE,include_hidden=True)
        buttons=[[make_button(text=f"{r['title']} · {AVAILABILITY.get(r['availability'],'အချက်အလက် ပြင်ဆင်နေဆဲ')}",callback_data=f"admin:edit:{r['id']}")] for r in rows]
        nav=[]
        if page>0: nav.append(make_button(text="⬅️",callback_data=f"admin:series:{page-1}"))
        if (page+1)*PAGE_SIZE<total: nav.append(make_button(text="️",callback_data=f"admin:series:{page+1}"))
        if nav: buttons.append(nav)
        buttons.append([make_button(text=" စီးရီး အသစ်ထည့်ရန်",callback_data="admin:add")])
        buttons.append([make_button(text="⬅️ စီမံခန့်ခွဲသူ စာမျက်နှာ",callback_data="admin")])
        await q.message.edit_text(f"{em('admin')} <b>စီးရီးစီမံခန့်ခွဲမှု</b>\nစုစုပေါင်း {total} ခု\n\nပြင်ဆင်လိုသော စီးရီးကို ရွေးချယ်ပါ။",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)); await q.answer()

    @dp.callback_query(F.data.startswith("admin:edit:"))
    async def admin_edit(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[2]); r=await db.get_series(sid)
        if not r: return await q.answer("မတွေ့ရှိပါ။",show_alert=True)
        kb=InlineKeyboardMarkup(inline_keyboard=[
            [make_button(text="အမည် ပြင်ရန်",callback_data=f"admin:field:{sid}:title"),make_button(text="ဖော်ပြချက် ပြင်ရန်",callback_data=f"admin:field:{sid}:description")],
            [make_button(text="အသုံးပြုနိုင်မှု အခြေအနေ ပြောင်းရန်",callback_data=f"admin:field:{sid}:availability"),make_button(text="မျက်နှာဖုံးပုံ ပြောင်းရန်",callback_data=f"admin:field:{sid}:cover_file_id")],
            [make_button(text="ပြသရန် / ဖျောက်ရန်",callback_data=f"admin:field:{sid}:visible"),make_button(text="အစီအစဉ် သတ်မှတ်ရန်",callback_data=f"admin:field:{sid}:sort_order")],
            [make_button(text=" Season အသစ်ထည့်ရန်",callback_data=f"admin:season:add:{sid}"),make_button(text=" Season များ",callback_data=f"admin:season:list:{sid}")],
            [make_button(text=" စီးရီး ဖျက်ရန်",callback_data=f"admin:delete:{sid}")],
            [make_button(text="⬅️ နောက်သို့",callback_data="admin:series:0")]])
        await q.message.edit_text(f"{em('admin')} <b>{esc(r['title'])}</b>\n\n<b>ရရှိနိုင်မှု</b>: {AVAILABILITY.get(r['availability'], AVAILABILITY['updating'])}\n<b>ပြသမှု</b>: {'ပြသထားသည်' if r['visible'] else 'ဖျောက်ထားသည်'}\n\nပြင်ဆင်လိုသည့်အချက်ကို ရွေးချယ်ပါ။",reply_markup=kb); await q.answer()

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
        await db.update_series(int(data["sid"]),"cover_file_id",m.photo[-1].file_id); await state.clear(); await m.answer(f"{em('success')} <b>မျက်နှာဖုံးပုံ ပြင်ဆင်ပြီးပါပြီ။</b>")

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
        await state.clear(); await m.answer(f"{em('success')} <b>စီးရီးအသစ် ထည့်ပြီးပါပြီ</b> #{result['id']} — {esc(data['title'])}",reply_markup=admin_kb())

    @dp.message(StateFilter(AdminFlow.new_cover))
    async def add_cover_skip(m: Message,state: FSMContext):
        if not is_admin(m.from_user.id): return
        if m.text.strip() != "-": return await m.answer("ဓာတ်ပုံ ပေးပို့ပါ။ မထည့်လိုပါက - ကို ပေးပို့ပါ။")
        data=await state.get_data()
        try: result=await db.create_series(data["title"],data["description"],data["availability"],None)
        except Exception as e: await state.clear(); return await m.answer(f"စီးရီး ထည့်၍ မရပါ: {e}")
        await state.clear(); await m.answer(f"{em('success')} <b>စီးရီးအသစ် ထည့်ပြီးပါပြီ</b> #{result['id']} — {esc(data['title'])}",reply_markup=admin_kb())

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
        await m.answer(f"{em('success')} <b>Season သိမ်းဆည်းပြီးပါပြီ။</b>",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[make_button(text="စီးရီး စီမံရန်",callback_data=f"admin:edit:{d['sid']}")]]))

    @dp.callback_query(F.data.startswith("admin:season:list:"))
    async def season_list(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[3]); rows=await db.seasons(sid)
        buttons=[]
        for index, r in enumerate(rows):
            buttons.append([make_button(text=f"ပြင်ရန် {r['season_name']}",callback_data=f"admin:season:edit:{sid}:{r['id']}"),make_button(text="အပေါ်",callback_data=f"admin:season:move:{sid}:{r['id']}:up"),make_button(text="အောက်",callback_data=f"admin:season:move:{sid}:{r['id']}:down"),make_button(text="ဖျက်",callback_data=f"admin:season:del:{sid}:{r['id']}")])
        buttons.append([make_button(text="⬅️ နောက်သို့",callback_data=f"admin:edit:{sid}")])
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
        await m.answer(f"{em('success')} <b>Season အချက်အလက် ပြင်ဆင်ပြီးပါပြီ။</b>",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[make_button(text="Season များ စီမံရန်",callback_data=f"admin:season:list:{d['sid']}")]]))

    @dp.callback_query(F.data.startswith("admin:season:move:"))
    async def season_move(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        _,_,_,sid,season_id,direction=q.data.split(":")
        await db.move_season(int(season_id),direction)
        rows=await db.seasons(int(sid)); buttons=[]
        for r in rows:
            buttons.append([make_button(text=f"ပြင်ရန် {r['season_name']}",callback_data=f"admin:season:edit:{sid}:{r['id']}"),make_button(text="အပေါ်",callback_data=f"admin:season:move:{sid}:{r['id']}:up"),make_button(text="အောက်",callback_data=f"admin:season:move:{sid}:{r['id']}:down"),make_button(text="ဖျက်",callback_data=f"admin:season:del:{sid}:{r['id']}")])
        buttons.append([make_button(text="⬅️ နောက်သို့",callback_data=f"admin:edit:{sid}")])
        await q.message.edit_text("Season များကို ပြင်ဆင်ခြင်း၊ အစီအစဉ်ပြောင်းခြင်း သို့မဟုတ် ဖျက်ခြင်း ပြုလုပ်နိုင်သည်။",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)); await q.answer("အစီအစဉ် ပြောင်းလဲပြီးပါပြီ။")

    @dp.callback_query(F.data.startswith("admin:season:del:"))
    async def season_delete(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        _,_,_,sid,season_id=q.data.split(":"); await db.remove_season(int(season_id)); await q.answer("Season ကို ဖယ်ရှားပြီးပါပြီ။")
        rows=await db.seasons(int(sid)); buttons=[]
        for r in rows:
            buttons.append([make_button(text=f"ပြင်ရန် {r['season_name']}",callback_data=f"admin:season:edit:{sid}:{r['id']}"),make_button(text="အပေါ်",callback_data=f"admin:season:move:{sid}:{r['id']}:up"),make_button(text="အောက်",callback_data=f"admin:season:move:{sid}:{r['id']}:down"),make_button(text="ဖျက်",callback_data=f"admin:season:del:{sid}:{r['id']}")])
        buttons.append([make_button(text="⬅️ နောက်သို့",callback_data=f"admin:edit:{sid}")])
        await q.message.edit_text("Season များကို ပြင်ဆင်ခြင်း၊ အစီအစဉ်ပြောင်းခြင်း သို့မဟုတ် ဖျက်ခြင်း ပြုလုပ်နိုင်သည်။",reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

    @dp.callback_query(F.data.startswith("admin:delete:"))
    async def delete_ask(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[2]); await q.message.edit_text("ဤစီးရီးနှင့် ၎င်း၏ Season စာရင်းကို ဖျက်မည်လား။ ဖျက်ပြီးပါက ပြန်လည်ရယူ၍ မရနိုင်ပါ။",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[make_button(text="ဖျက်ရန် အတည်ပြုပါ",callback_data=f"admin:deleteconfirm:{sid}"),make_button(text="မလုပ်တော့ပါ",callback_data=f"admin:edit:{sid}")]])); await q.answer()

    @dp.callback_query(F.data.startswith("admin:deleteconfirm:"))
    async def delete_confirm(q: CallbackQuery):
        if not is_admin(q.from_user.id): return await q.answer("ဝင်ရောက်ခွင့် မရှိပါ။",show_alert=True)
        sid=int(q.data.split(":")[2]); await db.delete_series(sid); await q.answer("စီးရီးကို ဖျက်ပြီးပါပြီ။")
        await q.message.edit_text("စီးရီးကို ဖျက်ပြီးပါပြီ။",reply_markup=admin_kb())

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
            await m.answer(f"{em('success')} <b>ဒေတာ ထည့်သွင်းပြီးပါပြီ</b> (မှတ်တမ်းများ ပေါင်းစည်းထားသည်):\n"+"\n".join(f"{k}: {v}" for k,v in counts.items()))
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
