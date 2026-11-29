"""All customer-facing text (Burmese). Edit wording here; nothing else needs to change.

Admin-panel screens stay in English (see admin.py).
Functions return HTML; E('role') inserts a premium emoji when available.
"""
from __future__ import annotations

from emoji import EMO

E = EMO.tag

# ---- button labels -------------------------------------------------------
BTN_CATALOG = "Series စာရင်း"
BTN_SEARCH = "ရှာဖွေရန်"
BTN_PACKAGES = "Package များ"
BTN_ACCOUNT = "ကျွန်ုပ်၏ အကောင့်"
BTN_HOME = "ပင်မစာမျက်နှာ"
BTN_BACK = "နောက်သို့"
BTN_PREV = "ယခင်"
BTN_NEXT = "နောက်ထပ်"
BTN_JOIN = "Channel Join ရန်"
BTN_VERIFY = "စစ်ဆေးမည်"
BTN_CONTACT = "Admin ကို ဆက်သွယ်ရန်"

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

_AVAILABILITY = {
    "free": "အခမဲ့",
    "basic": "Basic",
    "premium": "Premium",
    "vip": "VIP",
    "vvip": "VVIP",
    "updating": "ပြင်ဆင်နေဆဲ",
}
_PURCHASE_STATUS = {
    "pending": "စောင့်ဆိုင်းဆဲ",
    "approved": "အတည်ပြုပြီး",
    "rejected": "ငြင်းပယ်ထားသည်",
    "refunded": "ငွေပြန်အမ်းပြီး",
}


def availability(code: str) -> str:
    return _AVAILABILITY.get(code, _AVAILABILITY["updating"])


def purchase_status(code: str) -> str:
    return _PURCHASE_STATUS.get(code, code)


# ---- screens -------------------------------------------------------------
def welcome() -> str:
    return (f"{E('series')} <b>Animation by Asa</b>\n\n"
            "ကြိုဆိုပါတယ်။\nကြည့်ချင်တဲ့ Series ကို ရွေးချယ်ပါ။")


def gate() -> str:
    return (f"{E('series')} <b>Animation by Asa</b>\n\n"
            "အသုံးပြုရန် Channel ကို အရင် Join လုပ်ပေးပါ။\n"
            "Join လုပ်ပြီးလျှင် “စစ်ဆေးမည်” ကို နှိပ်ပါ။")


def catalog(total: int) -> str:
    if total == 0:
        return f"{E('catalog')} <b>Series စာရင်း</b>\n\nSeries မရှိသေးပါ။"
    return f"{E('catalog')} <b>Series စာရင်း</b> · {total} ခု\n\nကြည့်လိုသော Series ကို ရွေးချယ်ပါ။"


def search_prompt() -> str:
    return (f"{E('search')} <b>ရှာဖွေရန်</b>\n\n"
            "ရှာလိုသော Series အမည် (သို့) အမည်၏ တစ်စိတ်တစ်ပိုင်းကို ရိုက်ထည့်ပါ။")


def search_results(total: int, query_html: str) -> str:
    return (f"{E('search')} <b>ရှာဖွေမှု ရလဒ်</b> · {total} ခု\n\n"
            f"“{query_html}” နှင့် ကိုက်ညီသော Series များ")


def series_card(title_html: str, desc_html: str, label: str, season_lines: list[str]) -> str:
    parts = [f"{E('series')} <b>{title_html}</b>"]
    if desc_html:
        parts.append(desc_html)
    seasons = "\n".join(season_lines) if season_lines else "မရှိသေးပါ"
    parts.append(f"<b>အဆင့်:</b> {label}\n<b>Season များ:</b>\n{seasons}")
    return "\n\n".join(parts)


def packages() -> str:
    return (f"{E('packages')} <b>Package များ</b> (တစ်သက်စာ)\n\n"
            "<b>BASIC</b> — 6,000 MMK\nရွေးချယ်ထားသော Series ၁ ခု\n\n"
            "<b>PREMIUM</b> — 15,000 MMK\nPremium Series များ\n\n"
            "<b>VIP</b> — 25,000 MMK\nPremium + Family Guy Season 23 + BoJack Horseman Season အားလုံး\n\n"
            "<b>VVIP</b> — 35,000 MMK\nလက်ရှိနှင့် နောင်ထပ်တိုးမည့် Paid Series အားလုံး\n\n"
            "ဝယ်ယူလိုပါက Admin ကို ဆက်သွယ်ပါ။")


def account(user_id: int, joined: str, purchases: list[str], access: list[str]) -> str:
    bought = "\n".join(purchases) if purchases else "မှတ်တမ်း မရှိသေးပါ"
    owned = "\n".join(access) if access else "မရှိသေးပါ"
    return (f"{E('account')} <b>ကျွန်ုပ်၏ အကောင့်</b>\n\n"
            f"<b>ID:</b> <code>{user_id}</code>\n"
            f"<b>စတင်အသုံးပြုသည့်ရက်:</b> {joined}\n\n"
            f"<b>ဝယ်ယူမှု မှတ်တမ်း</b>\n{bought}\n\n"
            f"<b>ရရှိထားသော Access</b>\n{owned}")
