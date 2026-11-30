"""All customer-facing text (Burmese) and the visual style of the bot.

Edit wording here; nothing else needs to change. Admin-panel screens stay in English (admin.py).
Functions return HTML. E('role') inserts a Telegram Premium emoji (see emoji.py).

Style kit
  fancy()  - bold sans-serif Unicode letters, used ONLY for Latin labels (brand, headings, tier names).
             Burmese text and series titles are never converted, so search and reading stay normal.
  LINE     - decorative separator.   <blockquote> - boxed description.   ✦ - list bullet.
"""
from __future__ import annotations

import html

from emoji import EMO

E = EMO.tag


def fancy(text: str) -> str:
    """ABC abc 123 -> 𝗔𝗕𝗖 𝗮𝗯𝗰 𝟭𝟮𝟯 (Latin letters and digits only)."""
    out = []
    for ch in text:
        if "A" <= ch <= "Z":
            out.append(chr(0x1D5D4 + ord(ch) - 65))
        elif "a" <= ch <= "z":
            out.append(chr(0x1D5EE + ord(ch) - 97))
        elif "0" <= ch <= "9":
            out.append(chr(0x1D7EC + ord(ch) - 48))
        else:
            out.append(ch)
    return "".join(out)


LINE = "━━━━━━━━━━━━━━━━"
DOT = "✦"
BRAND = fancy("ANIMATION BY ASA")
TIERS = ("basic", "premium", "vip", "vvip")


def head(role: str, title: str) -> str:
    return f"{E(role)} {title}\n{LINE}"


# ---- button labels -------------------------------------------------------
BTN_CATALOG = f"{fancy('Series')} စာရင်း"
BTN_SEARCH = "ရှာဖွေရန်"
BTN_PACKAGES = f"{fancy('Package')} များ"
BTN_ACCOUNT = "ကျွန်ုပ်၏ အကောင့်"
BTN_HOME = "ပင်မစာမျက်နှာ"
BTN_BACK = "နောက်သို့"
BTN_PREV = "ယခင်"
BTN_NEXT = "နောက်ထပ်"
BTN_JOIN = "Channel Join ရန်"
BTN_VERIFY = "စစ်ဆေးမည်"
BTN_CONTACT = "Admin ကို ဆက်သွယ်ရန်"
BTN_WATCH_FREE = "အခမဲ့ Season ကြည့်ရန်"
BTN_WATCH = "ကြည့်ရှုရန်"
BTN_NEW = "အသစ်များ"
BTN_FAV = "သိမ်းထားသည်များ"
BTN_RECENT = "မကြာသေးမီ ကြည့်ခဲ့သည်များ"
BTN_FAV_ADD = "သိမ်းဆည်းမည်"
BTN_FAV_DEL = "သိမ်းထားပြီး ✓"
BTN_REPORT = "ပြဿနာ တင်ပြရန်"
BTN_NOTIFY_ON = "အသိပေးချက် · ဖွင့်ထားသည်"
BTN_NOTIFY_OFF = "အသိပေးချက် · ပိတ်ထားသည်"
BTN_OPEN_SERIES = "Series ကို ကြည့်ရန်"

# ---- short messages ------------------------------------------------------
VERIFIED = "အတည်ပြုပြီးပါပြီ ✅"
NOT_JOINED = "Channel အဖွဲ့ဝင်မှု မတွေ့ပါ။ Join လုပ်ပြီးမှ ထပ်စမ်းကြည့်ပါ။"
BLOCKED = "သင့်အကောင့်ကို ဤ Bot တွင် အသုံးပြုခွင့် ပိတ်ထားပါသည်။"
NOT_AVAILABLE = "ဤ Series ကို မရရှိနိုင်ပါ။"
NO_ACCESS = "ခွင့်ပြုချက် မရှိပါ။"
ERROR = "တစ်ခုခု မှားယွင်းသွားပါသည်။ ခဏနေမှ ပြန်စမ်းကြည့်ပါ။"
NO_RESULTS = "ကိုက်ညီသော Series မတွေ့ပါ။ အခြားအမည်ဖြင့် ထပ်ရှာကြည့်ပါ။"
HELP = "/start — ပင်မစာမျက်နှာ\n/help — အကူအညီ"
NO_DESC = "အသေးစိတ် ဖော်ပြချက်ကို မကြာမီ ထည့်သွင်းပါမည်။"
NO_FREE_LINK = "ဤ Season အတွက် လင့်ခ်ကို မကြာမီ ထည့်သွင်းပါမည်။"

FREE = "အခမဲ့"
PAID = "အခပေး"
UNLOCKED = "သင့်တွင် ရှိသည်"

MAINTENANCE = "Bot ကို ပြင်ဆင်နေပါသည်။ ခဏနေမှ ပြန်လည်ကြိုးစားပါ။"
FAV_ADDED = "သိမ်းဆည်းပြီးပါပြီ။ Season အသစ်ထည့်သွင်းလျှင် အကြောင်းကြားပါမည်။"
FAV_REMOVED = "သိမ်းထားသည်မှ ဖယ်ရှားပြီးပါပြီ။"
NOTIFY_NOW_ON = "အသိပေးချက်များကို ဖွင့်လိုက်ပါပြီ။"
NOTIFY_NOW_OFF = "အသိပေးချက်များကို ပိတ်လိုက်ပါပြီ။"
REPORT_THANKS = "တင်ပြပြီးပါပြီ။ ကျေးဇူးတင်ပါသည်။ စစ်ဆေးပြီး ပြင်ဆင်ပေးပါမည်။"
REPORT_DUPLICATE = "ဤ Series ကို ယခင်က တင်ပြပြီးဖြစ်ပြီး စစ်ဆေးနေပါသည်။"
REPORT_REASONS = {
    "link": "လင့်ခ် အလုပ်မလုပ်ပါ",
    "wrong": "အပိုင်း / ဇာတ်လမ်း မှားနေသည်",
    "other": "အခြား ပြဿနာ",
}
NO_NEW = "အသစ်ထည့်သွင်းထားသော Series မရှိသေးပါ။"
NO_FAV = "သိမ်းထားသော Series မရှိသေးပါ။\nSeries ကတ်တွင် “သိမ်းဆည်းမည်” ကို နှိပ်ပါ။"
NO_RECENT = "မကြာသေးမီက ကြည့်ခဲ့သော Series မရှိသေးပါ။"

_PURCHASE_STATUS = {
    "pending": "စောင့်ဆိုင်းဆဲ",
    "approved": "အတည်ပြုပြီး",
    "rejected": "ငြင်းပယ်ထားသည်",
    "refunded": "ငွေပြန်အမ်းပြီး",
}


def purchase_status(code: str) -> str:
    return _PURCHASE_STATUS.get(code, code)


# ---- series tags (catalog buttons) ---------------------------------------
def series_tag(availability: str, all_packages: bool, free_count: int) -> str:
    """Short label shown after the title in the catalog, e.g. 𝗩𝗜𝗣, 𝗙𝗥𝗘𝗘+𝗩𝗜𝗣, 𝗔𝗟𝗟."""
    if availability == "free":
        return fancy("FREE")
    base = "ALL" if all_packages else ("" if availability == "updating" else availability.upper())
    if free_count:
        return fancy("FREE" + ("+" + base if base else ""))
    return fancy(base) if base else "ပြင်ဆင်နေဆဲ"


def series_icon_role(availability: str, all_packages: bool, free_count: int) -> str:
    if availability == "free" or free_count:
        return "free"
    if all_packages:
        return "all"
    return availability if availability in TIERS else "series"


# ---- screens -------------------------------------------------------------
def welcome() -> str:
    return (f"{head('series', BRAND)}\n"
            f"{E('sparkle')} ကြိုဆိုပါတယ်။\n"
            "ကြည့်ချင်တဲ့ Series ကို ရွေးချယ်ပါ။")


def gate() -> str:
    return (f"{head('series', BRAND)}\n"
            f"{E('lock')} အသုံးပြုရန် Channel ကို အရင် Join လုပ်ပေးပါ။\n"
            f"{E('verify')} Join လုပ်ပြီးလျှင် “စစ်ဆေးမည်” ကို နှိပ်ပါ။")


def catalog(total: int) -> str:
    if total == 0:
        return f"{head('catalog', fancy('SERIES'))}\nSeries မရှိသေးပါ။"
    return (f"{head('catalog', fancy('SERIES') + f' · {total} ခု')}\n"
            f"{E('sparkle')} ကြည့်လိုသော Series ကို ရွေးချယ်ပါ။")


def search_prompt() -> str:
    return (f"{head('search', fancy('SEARCH'))}\n"
            "ရှာလိုသော Series အမည် (သို့) အမည်၏ တစ်စိတ်တစ်ပိုင်းကို ရိုက်ထည့်ပါ။")


def search_results(total: int, query_html: str) -> str:
    return (f"{head('search', fancy('RESULTS') + f' · {total} ခု')}\n"
            f"“{query_html}” နှင့် ကိုက်ညီသော Series များ")


def series_card(title_html: str, desc_html: str, availability: str, all_packages: bool,
                free_names: list[str], whole_free: bool, season_lines: list[str],
                owned: bool = False, pkg_names: list[str] | None = None) -> str:
    parts = [head("series", f"<b>{title_html}</b>")]
    if desc_html:
        parts.append(f"<blockquote>{desc_html}</blockquote>")
    info = []
    if owned:
        info.append(f"{E('ok')} <b>ဤ Series ကို ပိုင်ဆိုင်ထားသည်</b>")
    if all_packages:
        chips = " · ".join(fancy(t.upper()) for t in TIERS)
        info.append(f"{E('all')} <b>Package အားလုံးတွင် ပါဝင်သည်</b>\n{DOT} {chips}")
    elif availability == "updating":
        info.append(f"{E('new')} <b>အဆင့်</b> · ပြင်ဆင်နေဆဲ")
    elif availability != "free":
        info.append(f"{E(availability if availability in TIERS else 'paid')} <b>အဆင့်</b> · {fancy(availability.upper())}")
    if pkg_names and not all_packages:
        info.append(f"{E('packages')} <b>Package</b> · " + " · ".join(fancy(n) for n in pkg_names))
    if whole_free:
        info.append(f"{E('free')} <b>Season အားလုံး {FREE}</b>")
    elif free_names:
        info.append(f"{E('free')} <b>{FREE} ကြည့်ရှုနိုင်သည်</b> · " + ", ".join(free_names))
    if info:
        parts.append("\n".join(info))
    body = "\n".join(season_lines) if season_lines else "မရှိသေးပါ"
    parts.append(f"{LINE}\n{E('seasons')} {fancy('SEASONS')}\n{body}")
    return "\n\n".join(parts)


def season_line(name_html: str, is_free: bool, desc_html: str = "", unlocked: bool = False) -> str:
    if is_free:
        icon, label = E("free"), FREE
    elif unlocked:
        icon, label = E("ok"), UNLOCKED
    else:
        icon, label = E("paid"), PAID
    line = f"{icon} <b>{name_html}</b> · {label}"
    return f"{line}\n   <i>{desc_html}</i>" if desc_html else line


def free_seasons_screen(title_html: str, missing: list[str], owned: bool = False) -> str:
    title = (fancy("WATCH") if owned else fancy("FREE")) + " · " + f"<b>{title_html}</b>"
    text = (f"{head('watch' if owned else 'free', title)}\n"
            f"{E('watch')} ကြည့်လိုသော Season ကို နှိပ်ပါ။")
    if missing:
        text += f"\n\n{E('info')} လင့်ခ် မကြာမီ ထည့်သွင်းမည်: " + ", ".join(missing)
    return text


def packages(pkgs, counts: dict, all_titles: list[str], more: int = 0) -> str:
    """pkgs: rows with code, name, price_mmk, description (all editable by the admin)."""
    blocks = [head("packages", fancy("PACKAGES") + " · တစ်သက်စာ")]
    for p in pkgs:
        role = p["code"] if p["code"] in TIERS else "packages"
        block = f"{E(role)} {fancy(p['name'])} · <b>{p['price_mmk']:,} MMK</b>"
        if p["description"]:
            block += f"\n   {DOT} {html.escape(p['description'], quote=False)}"
        n = counts.get(p["code"], 0)
        if n:
            block += f"\n   {DOT} Series {n} ခု ပါဝင်သည်"
        blocks.append(block)
    text = "\n\n".join(blocks)
    if all_titles:
        items = "\n".join(f"{DOT} {html.escape(t, quote=False)}" for t in all_titles)
        if more:
            items += f"\n{DOT} … +{more}"
        text += (f"\n\n{LINE}\n{E('all')} <b>Package အားလုံးတွင် ပါဝင်သည်</b>\n"
                 f"<blockquote>{items}</blockquote>")
    text += f"\n\n{LINE}\n{E('free')} “{fancy('FREE')}” ပါသော Series များကို Series စာရင်းတွင် အခမဲ့ ကြည့်နိုင်ပါသည်။"
    text += f"\n{E('contact')} ဝယ်ယူလိုပါက Admin ကို ဆက်သွယ်ပါ။"
    return text


def package_detail(p, total: int) -> str:
    role = p["code"] if p["code"] in TIERS else "packages"
    text = head(role, f"{fancy(p['name'])} · <b>{p['price_mmk']:,} MMK</b>")
    if p["description"]:
        text += f"\n<blockquote>{html.escape(p['description'], quote=False)}</blockquote>"
    if total:
        text += f"\n{E('catalog')} <b>ပါဝင်သော Series</b> · {total} ခု\n{E('sparkle')} ကြည့်လိုသော Series ကို ရွေးချယ်ပါ။"
    else:
        text += "\n\nဤ Package အတွက် Series များကို မကြာမီ ထည့်သွင်းပါမည်။"
    return text


def new_shelf(total: int) -> str:
    if not total:
        return f"{head('new', fancy('NEW'))}\n{NO_NEW}"
    return (f"{head('new', fancy('NEW') + f' · {total} ခု')}\n"
            f"{E('sparkle')} မကြာသေးမီက ထည့်သွင်းထားသော Series နှင့် Season များ")


def favorites_screen(total: int) -> str:
    if not total:
        return f"{head('star', fancy('SAVED'))}\n{NO_FAV}"
    return f"{head('star', fancy('SAVED') + f' · {total} ခု')}\n{E('sparkle')} သင်သိမ်းထားသော Series များ"


def recent_screen(total: int) -> str:
    if not total:
        return f"{head('calendar', fancy('RECENT'))}\n{NO_RECENT}"
    return f"{head('calendar', fancy('RECENT'))}\n{E('sparkle')} မကြာသေးမီ ကြည့်ခဲ့သော Series များ"


def report_menu(title_html: str) -> str:
    return (f"{head('warn', fancy('REPORT'))}\n<b>{title_html}</b>\n"
            "ပြဿနာ အမျိုးအစားကို ရွေးချယ်ပါ။")


def new_season_message(title_html: str, season_html: str) -> str:
    return (f"{head('new', fancy('NEW SEASON'))}\n"
            f"{E('series')} <b>{title_html}</b>\n"
            f"{E('sparkle')} {season_html} အသစ် ထည့်သွင်းပြီးပါပြီ။")


def report_fixed_message(title_html: str) -> str:
    return f"{E('ok')} <b>{title_html}</b> — သင်တင်ပြသော ပြဿနာကို ပြင်ဆင်ပြီးပါပြီ။ ကျေးဇူးတင်ပါသည်။"


def account(user_id: int, joined: str, purchases: list[str], access: list[str], notify_on: bool = True) -> str:
    bought = "\n".join(purchases) if purchases else "မှတ်တမ်း မရှိသေးပါ"
    owned = "\n".join(access) if access else "မရှိသေးပါ"
    return (f"{head('account', fancy('MY ACCOUNT'))}\n"
            f"{E('id')} <b>ID</b> · <code>{user_id}</code>\n"
            f"{E('calendar')} <b>စတင်အသုံးပြုသည့်ရက်</b> · {joined}\n\n"
            f"{LINE}\n{E('packages')} <b>ဝယ်ယူမှု မှတ်တမ်း</b>\n{bought}\n\n"
            f"{E('lock')} <b>ရရှိထားသော Access</b>\n{owned}\n\n"
            f"{E('info')} <b>အသိပေးချက်</b> · {'ဖွင့်ထားသည်' if notify_on else 'ပိတ်ထားသည်'}")
