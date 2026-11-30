"""Telegram Premium (custom) emoji support.

The bot reads your emoji set once at startup, so you never need to copy emoji IDs.
Every place that shows an icon uses a *role* name (home, search, back ...).
A role is matched to an emoji in the set by its base emoji; if nothing matches it
quietly shows the normal emoji instead. Use /emojis (admin only) to see the set
with numbers, then EMOJI_MAP="home=12,search=7" to pick exact ones.
"""
from __future__ import annotations

import contextvars
import html
import logging
import re

log = logging.getLogger("asa_catalog")

# role -> candidate normal emoji. The first one is the fallback that is always shown
# when no premium emoji is available. Others are tried when matching the emoji set.
ROLES: dict[str, tuple[str, ...]] = {
    # navigation
    "home": ("🏠", "🏡"),
    "back": ("⬅️", "◀️", "↩️"),
    "prev": ("⬅️", "◀️"),
    "next": ("➡️", "▶️"),
    "up": ("⬆️", "🔼"),
    "down": ("⬇️", "🔽"),
    # main menu / screens
    "series": ("🎬", "🎥", "🍿", "📺"),
    "catalog": ("📚", "📖", "🗂", "📁"),
    "search": ("🔎", "🔍"),
    "packages": ("📦", "🎁", "🛍"),
    "account": ("👤", "👥", "🙂", "🧑", "🪪"),
    "admin": ("🛠", "⚙️", "🔧"),
    "join": ("📢", "📣"),
    "verify": ("✅", "☑️", "✔️"),
    "contact": ("💬", "📞", "✉️"),
    "watch": ("▶️", "🎬", "📺", "🍿"),
    "link": ("🔗", "🌐"),
    # access levels
    "free": ("🆓", "🎁", "🎉"),
    "paid": ("💎", "💰"),
    "basic": ("🥉", "🔹"),
    "premium": ("🥈", "⭐"),
    "vip": ("🥇", "👑"),
    "vvip": ("💎", "👑", "🔱"),
    "all": ("🌟", "✨", "💫"),
    "new": ("🆕", "🔥"),
    "lock": ("🔒", "🔐"),
    # small decorations
    "sparkle": ("✨", "💫", "🌟"),
    "star": ("⭐", "🌟"),
    "id": ("🆔", "🪪"),
    "calendar": ("📅", "🗓"),
    "info": ("ℹ️", "💡"),
    "pin": ("📌",),
    # admin actions
    "edit": ("✏️", "📝", "✍️"),
    "add": ("➕",),
    "delete": ("🗑", "❌"),
    "seasons": ("📋", "📑"),
    "export": ("📤",),
    "import": ("📥",),
    "eye": ("👁", "👀"),
    "ok": ("✅", "✔️"),
    "off": ("⬜", "◻️"),
    "warn": ("⚠️", "❗"),
    "settings": ("⚙️", "🛠"),
    "stats": ("📊", "📈"),
    "members": ("👥", "👤"),
    "maint": ("🚧", "🛠"),
    "buy": ("🛒", "💳"),
    "pay": ("💳", "💰"),
    "money": ("💵", "💰"),
    "receipt": ("🧾", "📄"),
    "channel": ("📢", "📣"),
}

# While True, everything renders with normal emoji only (used as an automatic fallback).
PLAIN: contextvars.ContextVar[bool] = contextvars.ContextVar("asa_plain", default=False)


def norm(value: str) -> str:
    """Drop the emoji variation selector so ❤ and ❤️ compare equal."""
    return (value or "").replace("\ufe0f", "")


def parse_emoji_map(raw: str) -> dict[str, int]:
    """'home=12, search=7' -> {'home': 12, 'search': 7}"""
    result: dict[str, int] = {}
    for part in (raw or "").split(","):
        if "=" not in part:
            continue
        role, _, number = part.partition("=")
        role, number = role.strip().lower(), number.strip()
        if role in ROLES and number.isdigit():
            result[role] = int(number)
    return result


def set_name_from(value: str) -> str:
    """Accepts 'tgmacicons' or 'https://t.me/addemoji/tgmacicons'."""
    return (value or "").strip().rstrip("/").split("/")[-1]


class Emoji:
    def __init__(self) -> None:
        self.enabled = False
        self.set_name = ""
        self.ids: list[str] = []          # custom emoji ids in set order
        self.chars: list[str] = []        # base emoji of each sticker (same order)
        self.by_char: dict[str, str] = {}  # normalised base emoji -> first id
        self.role_ids: dict[str, str] = {}
        self.role_index: dict[str, int] = {}
        self.manual: dict[str, int] = {}
        self._pattern: re.Pattern[str] | None = None

    async def load(self, bot, set_value: str, manual: dict[str, int] | None = None) -> None:
        self.enabled = False
        name = set_name_from(set_value)
        if not name:
            log.info("Custom emoji disabled (no EMOJI_SET).")
            return
        try:
            sticker_set = await bot.get_sticker_set(name)
        except Exception as exc:  # network, wrong name, ...
            log.warning("Could not load emoji set %r, using normal emoji: %s", name, exc)
            return
        stickers = [s for s in sticker_set.stickers if getattr(s, "custom_emoji_id", None)]
        if not stickers:
            log.warning("Emoji set %r has no custom emoji, using normal emoji.", name)
            return
        self.set_name = name
        self.ids = [s.custom_emoji_id for s in stickers]
        self.chars = [s.emoji or "⭐" for s in stickers]
        self.by_char = {}
        for char, cid in zip(self.chars, self.ids):
            self.by_char.setdefault(norm(char), cid)
        self.manual = dict(manual or {})
        self._build_roles(self.manual)
        self._build_pattern()
        self.enabled = True
        log.info("Custom emoji ready: set=%s, %s emoji, %s/%s roles matched",
                 name, len(self.ids), len(self.role_ids), len(ROLES))

    def _build_roles(self, manual: dict[str, int]) -> None:
        self.role_ids, self.role_index = {}, {}
        for role, candidates in ROLES.items():
            number = manual.get(role)
            if number and 1 <= number <= len(self.ids):
                self.role_ids[role] = self.ids[number - 1]
                self.role_index[role] = number
                continue
            for candidate in candidates:
                key = norm(candidate)
                if key in self.by_char:
                    cid = self.by_char[key]
                    self.role_ids[role] = cid
                    self.role_index[role] = self.ids.index(cid) + 1
                    break

    def assign(self, role: str, number: int | None) -> bool:
        """Pick emoji #number of the set for a role (None = back to automatic). Returns False if invalid."""
        if role not in ROLES or not self.ids:
            return False
        if number is None:
            self.manual.pop(role, None)
        elif 1 <= number <= len(self.ids):
            self.manual[role] = number
        else:
            return False
        self._build_roles(self.manual)
        return True

    def _build_pattern(self) -> None:
        keys = [k for k in self.by_char if k and not all(ord(c) < 128 for c in k)]
        keys.sort(key=len, reverse=True)
        if not keys:
            self._pattern = None
            return
        parts = ["".join(re.escape(c) + "\ufe0f?" for c in key) for key in keys]
        self._pattern = re.compile("|".join(parts))

    # ---- rendering -------------------------------------------------------
    def _custom_on(self) -> bool:
        return self.enabled and not PLAIN.get()

    def plain(self, role: str) -> str:
        candidates = ROLES.get(role)
        return candidates[0] if candidates else ""

    def icon(self, role: str) -> str | None:
        """Custom emoji id for a button icon, or None."""
        return self.role_ids.get(role) if self._custom_on() else None

    def tag(self, role: str) -> str:
        """Emoji for use inside message text (HTML)."""
        fallback = self.plain(role)
        cid = self.icon(role)
        return f'<tg-emoji emoji-id="{cid}">{fallback}</tg-emoji>' if cid else fallback

    def rich(self, text: str | None) -> str:
        """HTML-escape user/admin text and upgrade any emoji found in the set."""
        escaped = html.escape(text or "", quote=False)
        if not self._custom_on() or self._pattern is None:
            return escaped

        def swap(match: re.Match[str]) -> str:
            char = match.group(0)
            return f'<tg-emoji emoji-id="{self.by_char[norm(char)]}">{char}</tg-emoji>'

        return self._pattern.sub(swap, escaped)

    # ---- admin helper ----------------------------------------------------
    def preview_lines(self) -> list[str]:
        return [f'{i}. <tg-emoji emoji-id="{cid}">{ch}</tg-emoji> {ch}'
                for i, (cid, ch) in enumerate(zip(self.ids, self.chars), start=1)]

    def role_lines(self) -> list[str]:
        lines = []
        for role in ROLES:
            number = self.role_index.get(role)
            fallback = self.plain(role)
            if number:
                lines.append(f'<tg-emoji emoji-id="{self.ids[number - 1]}">{fallback}</tg-emoji> {role} → #{number}'
                             + (" (set by you)" if role in self.manual else ""))
            else:
                lines.append(f"{fallback} {role} → no match yet")
        return lines

    def role_summary(self) -> str:
        lines = []
        for role in ROLES:
            number = self.role_index.get(role)
            lines.append(f"{role} → #{number}" if number else f"{role} → normal emoji {self.plain(role)}")
        return "\n".join(lines)


EMO = Emoji()
