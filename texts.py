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
                free_names: list[str], whole_free: bool, season_lines: list[str]) -> str:
    parts = [head("series", f"<b>{title_html}</b>")]
    if desc_html:
        parts.append(f"<blockquote>{desc_html}</blockquote>")
    info = []
    if all_packages:
        chips = " · ".join(fancy(t.upper()) for t in TIERS)
        info.append(f"{E('all')} <b>Package အားလုံးတွင် ပါဝင်သည်</b>\n{DOT} {chips}")
    elif availability == "updating":
        info.append(f"{E('new')} <b>အဆင့်</b> · ပြင်ဆင်နေဆဲ")
    elif availability != "free":
        info.append(f"{E(availability if availability in TIERS else 'paid')} <b>အဆင့်</b> · {fancy(availability.upper())}")
    if whole_free:
        info.append(f"{E('free')} <b>Season အားလုံး {FREE}</b>")
    elif free_names:
        info.append(f"{E('free')} <b>{FREE} ကြည့်ရှုနိုင်သည်</b> · " + ", ".join(free_names))
    if info:
        parts.append("\n".join(info))
    body = "\n".join(season_lines) if season_lines else "မရှိသေးပါ"
    parts.append(f"{LINE}\n{E('seasons')} {fancy('SEASONS')}\n{body}")
    return "\n\n".join(parts)


def season_line(name_html: str, is_free: bool, desc_html: str = "") -> str:
    icon = E("free") if is_free else E("paid")
    line = f"{icon} <b>{name_html}</b> · {FREE if is_free else PAID}"
    return f"{line}\n   <i>{desc_html}</i>" if desc_html else line


def free_seasons_screen(title_html: str, missing: list[str]) -> str:
    text = (f"{head('free', fancy('FREE') + ' · ' + f'<b>{title_html}</b>')}\n"
            f"{E('watch')} ကြည့်လိုသော Season ကို နှိပ်ပါ။")
    if missing:
        text += f"\n\n{E('info')} လင့်ခ် မကြာမီ ထည့်သွင်းမည်: " + ", ".join(missing)
    return text


def packages(all_titles: list[str], more: int = 0) -> str:
    lines = [
        f"{head('packages', fancy('PACKAGES') + ' · တစ်သက်စာ')}",
        f"{E('basic')} {fancy('BASIC')} · <b>6,000 MMK</b>\n   {DOT} ရွေးချယ်ထားသော Series ၁ ခု",
        f"{E('premium')} {fancy('PREMIUM')} · <b>15,000 MMK</b>\n   {DOT} Premium Series များ",
        f"{E('vip')} {fancy('VIP')} · <b>25,000 MMK</b>\n   {DOT} Premium + Family Guy Season 23 + BoJack Horseman Season အားလုံး",
        f"{E('vvip')} {fancy('VVIP')} · <b>35,000 MMK</b>\n   {DOT} လက်ရှိနှင့် နောင်ထပ်တိုးမည့် Paid Series အားလုံး",
    ]
    text = "\n\n".join(lines)
    if all_titles:
        items = "\n".join(f"{DOT} {html.escape(t, quote=False)}" for t in all_titles)
        if more:
            items += f"\n{DOT} … +{more}"
        text += (f"\n\n{LINE}\n{E('all')} <b>Package အားလုံးတွင် ပါဝင်သည်</b>\n"
                 f"<blockquote>{items}</blockquote>")
    text += f"\n\n{LINE}\n{E('free')} “{fancy('FREE')}” ပါသော Series များကို Series စာရင်းတွင် အခမဲ့ ကြည့်နိုင်ပါသည်။"
    text += f"\n{E('contact')} ဝယ်ယူလိုပါက Admin ကို ဆက်သွယ်ပါ။"
    return text


def account(user_id: int, joined: str, purchases: list[str], access: list[str]) -> str:
    bought = "\n".join(purchases) if purchases else "မှတ်တမ်း မရှိသေးပါ"
    owned = "\n".join(access) if access else "မရှိသေးပါ"
    return (f"{head('account', fancy('MY ACCOUNT'))}\n"
            f"{E('id')} <b>ID</b> · <code>{user_id}</code>\n"
            f"{E('calendar')} <b>စတင်အသုံးပြုသည့်ရက်</b> · {joined}\n\n"
            f"{LINE}\n{E('packages')} <b>ဝယ်ယူမှု မှတ်တမ်း</b>\n{bought}\n\n"
            f"{E('lock')} <b>ရရှိထားသော Access</b>\n{owned}")
