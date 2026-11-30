"""PostgreSQL persistence for the Animation by asa catalog bot."""
from __future__ import annotations
import json
import os
from datetime import datetime
from typing import Any
import asyncpg

SCHEMA = r"""
CREATE TABLE IF NOT EXISTS members (
    telegram_id BIGINT PRIMARY KEY,
    username TEXT,
    first_name TEXT NOT NULL DEFAULT '',
    last_name TEXT NOT NULL DEFAULT '',
    language_code TEXT,
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    channel_verified BOOLEAN NOT NULL DEFAULT FALSE,
    channel_verified_at TIMESTAMPTZ,
    account_status TEXT NOT NULL DEFAULT 'active' CHECK (account_status IN ('active','restricted','blocked')),
    notes TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS series (
    id BIGSERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    cover_file_id TEXT,
    availability TEXT NOT NULL DEFAULT 'updating' CHECK (availability IN ('free','basic','premium','vip','vvip','updating')),
    visible BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order INTEGER NOT NULL DEFAULT 1000,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS series_title_ci_unique ON series (LOWER(title));
CREATE TABLE IF NOT EXISTS seasons (
    id BIGSERIAL PRIMARY KEY,
    series_id BIGINT NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    season_name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 1000,
    UNIQUE(series_id, season_name)
);
CREATE TABLE IF NOT EXISTS purchases (
    id BIGSERIAL PRIMARY KEY,
    telegram_id BIGINT NOT NULL REFERENCES members(telegram_id) ON DELETE RESTRICT,
    package_code TEXT NOT NULL,
    amount_mmk BIGINT NOT NULL CHECK (amount_mmk >= 0),
    payment_method TEXT NOT NULL DEFAULT 'manual',
    payment_reference TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','refunded')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reviewed_at TIMESTAMPTZ,
    reviewed_by BIGINT,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS entitlements (
    id BIGSERIAL PRIMARY KEY,
    telegram_id BIGINT NOT NULL REFERENCES members(telegram_id) ON DELETE CASCADE,
    entitlement_type TEXT NOT NULL,
    entitlement_key TEXT NOT NULL,
    source_purchase_id BIGINT REFERENCES purchases(id) ON DELETE SET NULL,
    granted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_at TIMESTAMPTZ,
    UNIQUE(telegram_id, entitlement_type, entitlement_key)
);
CREATE TABLE IF NOT EXISTS bot_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
ALTER TABLE series ADD COLUMN IF NOT EXISTS all_packages BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE seasons ADD COLUMN IF NOT EXISTS access TEXT NOT NULL DEFAULT 'paid' CHECK (access IN ('free','paid'));
ALTER TABLE seasons ADD COLUMN IF NOT EXISTS watch_url TEXT;
CREATE TABLE IF NOT EXISTS packages (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_mmk BIGINT NOT NULL DEFAULT 0 CHECK (price_mmk >= 0),
    description TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 100,
    visible BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS package_series (
    package_code TEXT NOT NULL REFERENCES packages(code) ON DELETE CASCADE,
    series_id BIGINT NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    PRIMARY KEY (package_code, series_id)
);
CREATE TABLE IF NOT EXISTS favorites (
    telegram_id BIGINT NOT NULL REFERENCES members(telegram_id) ON DELETE CASCADE,
    series_id BIGINT NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (telegram_id, series_id)
);
CREATE TABLE IF NOT EXISTS series_views (
    id BIGSERIAL PRIMARY KEY,
    telegram_id BIGINT NOT NULL,
    series_id BIGINT NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    viewed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS series_views_member_idx ON series_views(telegram_id, viewed_at DESC);
CREATE INDEX IF NOT EXISTS series_views_time_idx ON series_views(viewed_at);
CREATE TABLE IF NOT EXISTS search_log (
    id BIGSERIAL PRIMARY KEY,
    telegram_id BIGINT NOT NULL,
    query TEXT NOT NULL,
    results INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS reports (
    id BIGSERIAL PRIMARY KEY,
    telegram_id BIGINT NOT NULL,
    series_id BIGINT REFERENCES series(id) ON DELETE SET NULL,
    series_title TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS broadcasts (
    id BIGSERIAL PRIMARY KEY,
    created_by BIGINT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    photo_file_id TEXT,
    audience TEXT NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE members ADD COLUMN IF NOT EXISTS notify BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE members ADD COLUMN IF NOT EXISTS bot_blocked BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE seasons ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ;
ALTER TABLE seasons ALTER COLUMN created_at SET DEFAULT NOW();
ALTER TABLE series ADD COLUMN IF NOT EXISTS channel_id BIGINT;
CREATE TABLE IF NOT EXISTS payments (
    id BIGSERIAL PRIMARY KEY,
    telegram_id BIGINT NOT NULL REFERENCES members(telegram_id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('package','series','upgrade')),
    package_code TEXT NOT NULL,
    series_id BIGINT REFERENCES series(id) ON DELETE SET NULL,
    series_title TEXT NOT NULL DEFAULT '',
    from_package TEXT,
    method TEXT NOT NULL,
    expected_mmk BIGINT NOT NULL DEFAULT 0,
    amount_mmk BIGINT NOT NULL DEFAULT 0,
    reference TEXT NOT NULL DEFAULT '',
    receipt_date TEXT NOT NULL DEFAULT '',
    receipt_file_id TEXT,
    receipt_kind TEXT NOT NULL DEFAULT 'photo',
    receipt_hash TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','need_info')),
    warnings TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    customer_note TEXT NOT NULL DEFAULT '',
    reviewed_by BIGINT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS payments_member_idx ON payments(telegram_id, created_at DESC);
CREATE INDEX IF NOT EXISTS payments_status_idx ON payments(status, created_at);
CREATE INDEX IF NOT EXISTS payments_hash_idx ON payments(receipt_hash);
CREATE TABLE IF NOT EXISTS paid_invites (
    id BIGSERIAL PRIMARY KEY,
    invite_link TEXT NOT NULL UNIQUE,
    telegram_id BIGINT NOT NULL,
    series_id BIGINT REFERENCES series(id) ON DELETE CASCADE,
    channel_id BIGINT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    used BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS audit_log (
    id BIGSERIAL PRIMARY KEY,
    actor_id BIGINT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS purchases_member_idx ON purchases(telegram_id, created_at DESC);
CREATE INDEX IF NOT EXISTS entitlements_member_idx ON entitlements(telegram_id, revoked_at);
"""

NEW_DAYS = max(1, int(os.getenv("NEW_DAYS", "14")))  # how long a series/season counts as "new"
NEW_SQL = (f"(series.created_at > NOW() - INTERVAL '{NEW_DAYS} days' OR EXISTS "
           f"(SELECT 1 FROM seasons n WHERE n.series_id = series.id AND n.created_at > NOW() - INTERVAL '{NEW_DAYS} days'))")
# Columns every series list needs: the row itself, how many seasons are free, and whether it is new.
LIST_COLS = (f"series.*, (SELECT COUNT(*) FROM seasons s WHERE s.series_id = series.id AND s.access = 'free') AS free_count, "
             f"{NEW_SQL} AS is_new")

DEFAULT_PACKAGES = [  # code, name, price (MMK), description (shown to customers; editable in the admin panel)
    ("basic", "BASIC", 6000, "ရွေးချယ်ထားသော Series ၁ ခု", 10),
    ("premium", "PREMIUM", 15000, "Premium Series များ", 20),
    ("vip", "VIP", 25000, "Premium + Family Guy Season 23 + BoJack Horseman Season အားလုံး", 30),
    ("vvip", "VVIP", 35000, "လက်ရှိနှင့် နောင်ထပ်တိုးမည့် Paid Series အားလုံး", 40),
]

SEED_SERIES = [
    ("The Boondocks", "", "updating"),
    ("Scavenger Reign", "", "updating"),
    ("Final Space", "", "updating"),
    ("Over the Garden Wall", "", "updating"),
    ("BoJack Horseman", "", "updating"),
    ("Pantheon", "", "updating"),
    ("Smiling Friends", "", "updating"),
    ("Black Dynamite", "", "vvip"),
    ("The Venture Bros.", "", "vvip"),
    ("Family Guy", "", "updating"),
    ("The Simpsons", "", "updating"),
    ("Rick and Morty", "", "updating"),
    ("The Big Lez Show", "", "updating"),
    ("Adventure Time", "", "updating"),
    ("Fionna and Cake", "", "updating"),
    ("Castlevania", "", "updating"),
    ("Castlevania: Nocturne", "", "updating"),
    ("The Mighty Nein", "", "updating"),
    ("Adventure Time: Side Quests", "", "updating"),
    ("Paradise PD", "", "updating"),
    ("Twilight of the Gods", "", "updating"),
    ("Blue Eye Samurai", "", "updating"),
    ("President Curtis", "", "updating"),
    ("Star Trek: Lower Decks", "", "updating"),
    ("Steven Universe", "", "updating"),
    ("Captain Fall", "", "free"),
    ("Scooby-Doo", "", "free"),
    ("Common Side Effects", "", "free"),
    ("Primal", "", "free"),
]

def _dt(value):
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value

class Database:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        self.pool = await asyncpg.create_pool(self.dsn, min_size=1, max_size=8, command_timeout=30)
        async with self.pool.acquire() as conn:
            await conn.execute(SCHEMA)
            # Seed the starter catalog only once, and only into an empty catalog, so deleted or
            # renamed series are never re-created on restart.
            seeded = await conn.fetchval("SELECT value FROM bot_settings WHERE key='catalog_seeded'")
            if not seeded:
                if await conn.fetchval("SELECT COUNT(*) FROM series") == 0:
                    for title, description, availability in SEED_SERIES:
                        await conn.execute(
                            "INSERT INTO series(title, description, availability, created_at, updated_at) "
                            "VALUES($1,$2,$3,NOW() - INTERVAL '60 days',NOW() - INTERVAL '60 days') ON CONFLICT DO NOTHING",
                            title, description, availability,
                        )
                await conn.execute("INSERT INTO bot_settings(key,value) VALUES('catalog_seeded','1') ON CONFLICT(key) DO NOTHING")
            if await conn.fetchval("SELECT COUNT(*) FROM packages") == 0:
                for code, name, price, description, order in DEFAULT_PACKAGES:
                    await conn.execute("INSERT INTO packages(code,name,price_mmk,description,sort_order) VALUES($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING",
                                       code, name, price, description, order)

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()

    def _pool(self) -> asyncpg.Pool:
        if not self.pool:
            raise RuntimeError("Database is not connected")
        return self.pool

    async def upsert_member(self, user: Any) -> str:
        """Create/update the member row and return its account_status (active/restricted/blocked)."""
        async with self._pool().acquire() as c:
            return await c.fetchval("""INSERT INTO members(telegram_id,username,first_name,last_name,language_code)
                VALUES($1,$2,$3,$4,$5) ON CONFLICT(telegram_id) DO UPDATE SET
                username=EXCLUDED.username, first_name=EXCLUDED.first_name,
                last_name=EXCLUDED.last_name, language_code=EXCLUDED.language_code,
                last_seen_at=NOW(), bot_blocked=FALSE RETURNING account_status""", user.id, user.username, user.first_name or "", user.last_name or "", user.language_code)

    async def set_verified(self, telegram_id: int, verified: bool) -> None:
        async with self._pool().acquire() as c:
            await c.execute("UPDATE members SET channel_verified=$2, channel_verified_at=CASE WHEN $2 THEN NOW() ELSE channel_verified_at END WHERE telegram_id=$1", telegram_id, verified)

    async def member(self, telegram_id: int):
        async with self._pool().acquire() as c:
            return await c.fetchrow("SELECT * FROM members WHERE telegram_id=$1", telegram_id)

    async def account_overview(self, telegram_id: int):
        """Member row, latest purchases and active entitlements for the 'My account' screen."""
        async with self._pool().acquire() as c:
            member = await c.fetchrow("SELECT * FROM members WHERE telegram_id=$1", telegram_id)
            purchases = await c.fetch("SELECT package_code,amount_mmk,status,created_at FROM purchases WHERE telegram_id=$1 ORDER BY created_at DESC LIMIT 10", telegram_id)
            entitlements = await c.fetch("SELECT entitlement_type,entitlement_key FROM entitlements WHERE telegram_id=$1 AND revoked_at IS NULL", telegram_id)
        return member, purchases, entitlements

    async def list_series(self, page: int = 0, page_size: int = 6, search: str | None = None, include_hidden: bool = False, kind: str | None = None):
        if search is not None:  # treat %, _ and \ typed by users as plain characters
            search = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        async with self._pool().acquire() as c:
            where = "WHERE ($1 OR visible=TRUE) AND ($2::TEXT IS NULL OR title ILIKE '%' || $2 || '%' ESCAPE '\\')"
            if kind == "paid":
                where += " AND series.availability NOT IN ('free','updating')"
            elif kind == "free":
                where += " AND (series.availability = 'free' OR EXISTS (SELECT 1 FROM seasons fs WHERE fs.series_id = series.id AND fs.access = 'free'))"
            rows = await c.fetch(f"SELECT {LIST_COLS} FROM series {where} ORDER BY sort_order, LOWER(title) LIMIT $3 OFFSET $4", include_hidden, search, page_size, page * page_size)
            total = await c.fetchval(f"SELECT COUNT(*) FROM series {where}", include_hidden, search)
            return rows, total

    async def get_series(self, series_id: int):
        async with self._pool().acquire() as c:
            return await c.fetchrow("SELECT * FROM series WHERE id=$1", series_id)

    async def seasons(self, series_id: int):
        async with self._pool().acquire() as c:
            return await c.fetch("SELECT * FROM seasons WHERE series_id=$1 ORDER BY sort_order,id", series_id)

    async def create_series(self, title: str, description: str, availability: str, cover_file_id: str | None):
        async with self._pool().acquire() as c:
            return await c.fetchrow("INSERT INTO series(title,description,availability,cover_file_id) VALUES($1,$2,$3,$4) RETURNING id", title, description, availability, cover_file_id)

    async def update_series(self, sid: int, field: str, value: Any) -> None:
        allowed = {"title", "description", "availability", "cover_file_id", "visible", "sort_order", "all_packages", "channel_id"}
        if field not in allowed:
            raise ValueError("Unsupported series field")
        async with self._pool().acquire() as c:
            await c.execute(f"UPDATE series SET {field}=$2, updated_at=NOW() WHERE id=$1", sid, value)

    async def delete_series(self, sid: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("DELETE FROM series WHERE id=$1", sid)

    async def add_season(self, sid: int, name: str, description: str = "") -> int:
        async with self._pool().acquire() as c:
            return await c.fetchval("INSERT INTO seasons(series_id,season_name,description,sort_order) VALUES($1,$2,$3,(SELECT COALESCE(MAX(sort_order),0)+10 FROM seasons WHERE series_id=$1)) ON CONFLICT(series_id,season_name) DO UPDATE SET description=EXCLUDED.description RETURNING id", sid, name, description)

    async def add_seasons_bulk(self, sid: int, names: list[str]) -> int:
        """Create several seasons at once; names that already exist are left untouched. Returns how many were created."""
        created = 0
        async with self._pool().acquire() as c:
            for name in names:
                new_id = await c.fetchval("INSERT INTO seasons(series_id,season_name,sort_order) VALUES($1,$2,(SELECT COALESCE(MAX(sort_order),0)+10 FROM seasons WHERE series_id=$1)) ON CONFLICT(series_id,season_name) DO NOTHING RETURNING id", sid, name)
                if new_id:
                    created += 1
        return created

    async def update_season(self, season_id: int, name: str, description: str):
        async with self._pool().acquire() as c:
            await c.execute("UPDATE seasons SET season_name=$2, description=$3 WHERE id=$1", season_id, name, description)

    async def move_season(self, season_id: int, direction: str):
        if direction not in {"up", "down"}: raise ValueError("Invalid direction")
        async with self._pool().acquire() as c:
            current = await c.fetchrow("SELECT series_id FROM seasons WHERE id=$1", season_id)
            if not current: return
            rows = await c.fetch("SELECT id FROM seasons WHERE series_id=$1 ORDER BY sort_order,id", current["series_id"])
            ids = [r["id"] for r in rows]
            if season_id not in ids: return
            index = ids.index(season_id)
            target = index - 1 if direction == "up" else index + 1
            if target < 0 or target >= len(ids): return
            ids[index], ids[target] = ids[target], ids[index]
            async with c.transaction():
                for position, sid in enumerate(ids, start=1):
                    await c.execute("UPDATE seasons SET sort_order=$2 WHERE id=$1", sid, position * 10)

    async def remove_season(self, season_id: int):
        async with self._pool().acquire() as c:
            await c.execute("DELETE FROM seasons WHERE id=$1", season_id)

    # ---- packages ----------------------------------------------------------
    async def packages(self, include_hidden: bool = False):
        async with self._pool().acquire() as c:
            return await c.fetch("SELECT * FROM packages WHERE ($1 OR visible) ORDER BY sort_order, code", include_hidden)

    async def get_package(self, code: str):
        async with self._pool().acquire() as c:
            return await c.fetchrow("SELECT * FROM packages WHERE code=$1", code)

    async def update_package(self, code: str, field: str, value: Any) -> None:
        if field not in {"name", "price_mmk", "description", "visible"}:
            raise ValueError("Unsupported package field")
        async with self._pool().acquire() as c:
            await c.execute(f"UPDATE packages SET {field}=$2 WHERE code=$1", code, value)

    async def package_counts(self) -> dict[str, int]:
        """Visible series per package (explicitly chosen ones plus 'included in all packages')."""
        async with self._pool().acquire() as c:
            rows = await c.fetch("""SELECT p.code, COUNT(s.id) AS n FROM packages p
                LEFT JOIN series s ON s.visible AND (s.all_packages OR EXISTS
                    (SELECT 1 FROM package_series ps WHERE ps.package_code = p.code AND ps.series_id = s.id))
                GROUP BY p.code""")
        return {r["code"]: r["n"] for r in rows}

    async def package_series_page(self, code: str, page: int, page_size: int):
        where = "series.visible AND (series.all_packages OR series.id IN (SELECT series_id FROM package_series WHERE package_code=$1))"
        async with self._pool().acquire() as c:
            rows = await c.fetch(f"SELECT {LIST_COLS} FROM series WHERE {where} ORDER BY series.sort_order, LOWER(series.title) LIMIT $2 OFFSET $3",
                                 code, page_size, page * page_size)
            total = await c.fetchval(f"SELECT COUNT(*) FROM series WHERE {where}", code)
        return rows, total

    async def package_series_ids(self, code: str) -> set[int]:
        async with self._pool().acquire() as c:
            rows = await c.fetch("SELECT series_id FROM package_series WHERE package_code=$1", code)
        return {r["series_id"] for r in rows}

    async def toggle_package_series(self, code: str, series_id: int) -> bool:
        """Add the series to the package, or remove it if it is already there. Returns True if it is now included."""
        async with self._pool().acquire() as c:
            removed = await c.fetchval("DELETE FROM package_series WHERE package_code=$1 AND series_id=$2 RETURNING 1", code, series_id)
            if removed:
                return False
            await c.execute("INSERT INTO package_series(package_code,series_id) VALUES($1,$2) ON CONFLICT DO NOTHING", code, series_id)
            return True

    async def series_package_codes(self, series_id: int) -> list[str]:
        async with self._pool().acquire() as c:
            rows = await c.fetch("""SELECT ps.package_code FROM package_series ps JOIN packages p ON p.code = ps.package_code
                WHERE ps.series_id=$1 ORDER BY p.sort_order, p.code""", series_id)
        return [r["package_code"] for r in rows]

    # ---- new shelf, favorites, recently viewed -----------------------------
    async def new_series_page(self, page: int, page_size: int):
        where = f"series.visible AND {NEW_SQL}"
        async with self._pool().acquire() as c:
            rows = await c.fetch(f"""SELECT {LIST_COLS} FROM series WHERE {where}
                ORDER BY GREATEST(series.created_at, COALESCE((SELECT MAX(n2.created_at) FROM seasons n2 WHERE n2.series_id = series.id), series.created_at)) DESC,
                LOWER(series.title) LIMIT $1 OFFSET $2""", page_size, page * page_size)
            total = await c.fetchval(f"SELECT COUNT(*) FROM series WHERE {where}")
        return rows, total

    async def is_favorite(self, telegram_id: int, series_id: int) -> bool:
        async with self._pool().acquire() as c:
            return bool(await c.fetchval("SELECT EXISTS(SELECT 1 FROM favorites WHERE telegram_id=$1 AND series_id=$2)", telegram_id, series_id))

    async def toggle_favorite(self, telegram_id: int, series_id: int) -> bool:
        """Returns True if the series is now a favorite."""
        async with self._pool().acquire() as c:
            removed = await c.fetchval("DELETE FROM favorites WHERE telegram_id=$1 AND series_id=$2 RETURNING 1", telegram_id, series_id)
            if removed:
                return False
            await c.execute("INSERT INTO favorites(telegram_id,series_id) VALUES($1,$2) ON CONFLICT DO NOTHING", telegram_id, series_id)
            return True

    async def favorite_page(self, telegram_id: int, page: int, page_size: int):
        async with self._pool().acquire() as c:
            rows = await c.fetch(f"""SELECT {LIST_COLS} FROM series JOIN favorites f ON f.series_id = series.id AND f.telegram_id = $1
                WHERE series.visible ORDER BY f.created_at DESC LIMIT $2 OFFSET $3""", telegram_id, page_size, page * page_size)
            total = await c.fetchval("SELECT COUNT(*) FROM favorites f JOIN series ON series.id = f.series_id WHERE f.telegram_id=$1 AND series.visible", telegram_id)
        return rows, total

    async def followers(self, series_id: int) -> list[int]:
        """Members who saved this series and can still be messaged."""
        async with self._pool().acquire() as c:
            rows = await c.fetch("""SELECT f.telegram_id FROM favorites f JOIN members m ON m.telegram_id = f.telegram_id
                WHERE f.series_id=$1 AND m.account_status <> 'blocked' AND NOT m.bot_blocked AND m.notify""", series_id)
        return [r["telegram_id"] for r in rows]

    async def log_view(self, telegram_id: int, series_id: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("INSERT INTO series_views(telegram_id,series_id) VALUES($1,$2)", telegram_id, series_id)

    async def recent_series(self, telegram_id: int, limit: int = 8):
        async with self._pool().acquire() as c:
            return await c.fetch(f"""SELECT {LIST_COLS} FROM series
                JOIN (SELECT series_id, MAX(viewed_at) AS last_view FROM series_views WHERE telegram_id=$1 GROUP BY series_id) v
                ON v.series_id = series.id WHERE series.visible ORDER BY v.last_view DESC LIMIT $2""", telegram_id, limit)

    async def log_search(self, telegram_id: int, query: str, results: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("INSERT INTO search_log(telegram_id,query,results) VALUES($1,$2,$3)", telegram_id, query[:80], results)

    async def prune_logs(self) -> None:
        async with self._pool().acquire() as c:
            await c.execute("DELETE FROM series_views WHERE viewed_at < NOW() - INTERVAL '90 days'")
            await c.execute("DELETE FROM search_log WHERE created_at < NOW() - INTERVAL '90 days'")

    # ---- problem reports ---------------------------------------------------
    async def create_report(self, telegram_id: int, series_id: int, title: str, reason: str) -> int | None:
        """Returns the new report id, or None if this member already has an open report for the series."""
        async with self._pool().acquire() as c:
            if await c.fetchval("SELECT id FROM reports WHERE telegram_id=$1 AND series_id=$2 AND status='open'", telegram_id, series_id):
                return None
            return await c.fetchval("INSERT INTO reports(telegram_id,series_id,series_title,reason) VALUES($1,$2,$3,$4) RETURNING id",
                                    telegram_id, series_id, title, reason)

    async def reports_page(self, page: int, page_size: int):
        async with self._pool().acquire() as c:
            rows = await c.fetch("SELECT * FROM reports WHERE status='open' ORDER BY created_at LIMIT $1 OFFSET $2", page_size, page * page_size)
            total = await c.fetchval("SELECT COUNT(*) FROM reports WHERE status='open'")
        return rows, total

    async def get_report(self, report_id: int):
        async with self._pool().acquire() as c:
            return await c.fetchrow("SELECT * FROM reports WHERE id=$1", report_id)

    async def resolve_report(self, report_id: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("UPDATE reports SET status='resolved', resolved_at=NOW() WHERE id=$1", report_id)

    # ---- members -----------------------------------------------------------
    async def find_member(self, query: str):
        q = query.strip().lstrip("@")
        async with self._pool().acquire() as c:
            if q.isdigit():
                return await c.fetchrow("SELECT * FROM members WHERE telegram_id=$1", int(q))
            return await c.fetchrow("SELECT * FROM members WHERE LOWER(username)=LOWER($1)", q)

    async def set_member_field(self, telegram_id: int, field: str, value: Any) -> None:
        if field not in {"account_status", "notes", "notify", "bot_blocked"}:
            raise ValueError("Unsupported member field")
        async with self._pool().acquire() as c:
            await c.execute(f"UPDATE members SET {field}=$2 WHERE telegram_id=$1", telegram_id, value)

    async def reachable_members(self) -> list[int]:
        """Everyone an announcement may be sent to (not blocked, has not blocked the bot, notifications on)."""
        async with self._pool().acquire() as c:
            rows = await c.fetch("SELECT telegram_id FROM members WHERE account_status <> 'blocked' AND NOT bot_blocked AND notify")
        return [r["telegram_id"] for r in rows]

    async def entitlements_of(self, telegram_id: int):
        async with self._pool().acquire() as c:
            return await c.fetch("SELECT id,entitlement_type,entitlement_key FROM entitlements WHERE telegram_id=$1 AND revoked_at IS NULL ORDER BY id", telegram_id)

    async def owners_candidates(self):
        """Active entitlements of members who can still be messaged: used to find who owns a series."""
        async with self._pool().acquire() as c:
            return await c.fetch("""SELECT e.telegram_id, e.entitlement_type, e.entitlement_key FROM entitlements e
                JOIN members m ON m.telegram_id = e.telegram_id
                WHERE e.revoked_at IS NULL AND m.account_status <> 'blocked' AND NOT m.bot_blocked AND m.notify""")

    async def grant_entitlement(self, telegram_id: int, kind: str, key: str) -> None:
        async with self._pool().acquire() as c:
            await c.execute("""INSERT INTO entitlements(telegram_id,entitlement_type,entitlement_key) VALUES($1,$2,$3)
                ON CONFLICT(telegram_id,entitlement_type,entitlement_key) DO UPDATE SET revoked_at=NULL, granted_at=NOW()""",
                            telegram_id, kind, key)

    async def revoke_entitlement(self, entitlement_id: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("UPDATE entitlements SET revoked_at=NOW() WHERE id=$1", entitlement_id)

    # ---- statistics and broadcasts ------------------------------------------
    async def stats(self) -> dict[str, Any]:
        async with self._pool().acquire() as c:
            m = await c.fetchrow("""SELECT COUNT(*) AS total,
                COUNT(*) FILTER (WHERE NOT bot_blocked AND account_status <> 'blocked') AS reachable,
                COUNT(*) FILTER (WHERE joined_at > NOW() - INTERVAL '7 days') AS new7,
                COUNT(*) FILTER (WHERE joined_at > NOW() - INTERVAL '30 days') AS new30,
                COUNT(*) FILTER (WHERE last_seen_at > NOW() - INTERVAL '7 days') AS active7,
                COUNT(*) FILTER (WHERE NOT notify) AS muted,
                COUNT(*) FILTER (WHERE account_status = 'blocked') AS blocked,
                COUNT(*) FILTER (WHERE account_status = 'restricted') AS restricted
                FROM members""")
            top = await c.fetch("""SELECT s.title, COUNT(*) AS n FROM series_views v JOIN series s ON s.id = v.series_id
                WHERE v.viewed_at > NOW() - INTERVAL '30 days' GROUP BY s.id, s.title ORDER BY n DESC, s.title LIMIT 5""")
            nores = await c.fetch("""SELECT LOWER(query) AS q, COUNT(*) AS n FROM search_log
                WHERE results = 0 AND created_at > NOW() - INTERVAL '30 days' GROUP BY LOWER(query) ORDER BY n DESC, q LIMIT 5""")
            favorites = await c.fetchval("SELECT COUNT(*) FROM favorites")
            reports = await c.fetchval("SELECT COUNT(*) FROM reports WHERE status='open'")
            last_bc = await c.fetchrow("SELECT sent, failed, created_at FROM broadcasts ORDER BY id DESC LIMIT 1")
        return {"members": dict(m), "top": [dict(r) for r in top], "nores": [dict(r) for r in nores],
                "favorites": favorites, "reports": reports, "last_broadcast": dict(last_bc) if last_bc else None}

    async def log_broadcast(self, created_by: int, text: str, photo: str | None, audience: str, sent: int, failed: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("INSERT INTO broadcasts(created_by,text,photo_file_id,audience,sent,failed) VALUES($1,$2,$3,$4,$5,$6)",
                            created_by, text[:4000], photo, audience, sent, failed)

    # ---- payments (buying) --------------------------------------------------
    async def create_payment(self, f: dict[str, Any]):
        cols = ["telegram_id", "kind", "package_code", "series_id", "series_title", "from_package", "method", "expected_mmk",
                "amount_mmk", "reference", "receipt_date", "receipt_file_id", "receipt_kind", "receipt_hash", "warnings"]
        marks = ",".join(f"${i + 1}" for i in range(len(cols)))
        async with self._pool().acquire() as c:
            return await c.fetchrow(f"INSERT INTO payments({','.join(cols)}) VALUES({marks}) RETURNING *", *[f.get(k) for k in cols])

    async def get_payment(self, payment_id: int):
        async with self._pool().acquire() as c:
            return await c.fetchrow("SELECT * FROM payments WHERE id=$1", payment_id)

    async def payments_page(self, status: str, page: int, size: int):
        async with self._pool().acquire() as c:
            if status == "all":
                rows = await c.fetch("SELECT * FROM payments ORDER BY created_at DESC LIMIT $1 OFFSET $2", size, page * size)
                total = await c.fetchval("SELECT COUNT(*) FROM payments")
            else:
                rows = await c.fetch("SELECT * FROM payments WHERE status=$1 ORDER BY created_at LIMIT $2 OFFSET $3", status, size, page * size)
                total = await c.fetchval("SELECT COUNT(*) FROM payments WHERE status=$1", status)
        return rows, total

    async def payment_counts(self) -> dict[str, int]:
        async with self._pool().acquire() as c:
            rows = await c.fetch("SELECT status, COUNT(*) AS n FROM payments GROUP BY status")
        return {r["status"]: r["n"] for r in rows}

    async def payments_of(self, telegram_id: int, limit: int = 8):
        async with self._pool().acquire() as c:
            return await c.fetch("SELECT * FROM payments WHERE telegram_id=$1 ORDER BY created_at DESC LIMIT $2", telegram_id, limit)

    async def open_payment_count(self, telegram_id: int) -> int:
        async with self._pool().acquire() as c:
            return await c.fetchval("SELECT COUNT(*) FROM payments WHERE telegram_id=$1 AND status IN ('pending','need_info')", telegram_id)

    async def set_payment_status(self, payment_id: int, status: str, reviewer: int | None, note: str = "") -> None:
        async with self._pool().acquire() as c:
            await c.execute("""UPDATE payments SET status=$2, note=$3, reviewed_by=$4,
                reviewed_at = CASE WHEN $2::TEXT IN ('approved','rejected') THEN NOW() ELSE reviewed_at END,
                updated_at=NOW() WHERE id=$1""", payment_id, status, note, reviewer)

    async def add_customer_note(self, payment_id: int, text: str) -> None:
        """A customer's reply to a request for more information; the payment goes back to the review queue."""
        async with self._pool().acquire() as c:
            await c.execute("""UPDATE payments SET status='pending', updated_at=NOW(),
                customer_note = CASE WHEN customer_note = '' THEN $2 ELSE customer_note || E'\n' || $2 END WHERE id=$1""",
                            payment_id, text[:1000])

    async def duplicate_payments(self, reference: str, receipt_hash: str, exclude_id: int = 0) -> list[int]:
        async with self._pool().acquire() as c:
            rows = await c.fetch("""SELECT id FROM payments WHERE id <> $3 AND
                (($1 <> '' AND LOWER(reference) = LOWER($1)) OR ($2 <> '' AND receipt_hash = $2)) ORDER BY id LIMIT 5""",
                                 reference or "", receipt_hash or "", exclude_id)
        return [r["id"] for r in rows]

    async def search_payments(self, query: str, page: int, size: int):
        q = query.strip().lstrip("@")
        args: list[Any]
        if q.isdigit():
            where, args = "p.telegram_id = $1", [int(q)]
        elif q.upper().startswith("PAY-") and q[4:].isdigit():
            where, args = "p.id = $1", [int(q[4:])]
        else:
            like = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where, args = "m.username ILIKE '%' || $1 || '%' ESCAPE '\\'", [like]
        async with self._pool().acquire() as c:
            rows = await c.fetch(f"""SELECT p.* FROM payments p LEFT JOIN members m ON m.telegram_id = p.telegram_id
                WHERE {where} ORDER BY p.created_at DESC LIMIT $2 OFFSET $3""", args[0], size, page * size)
            total = await c.fetchval(f"SELECT COUNT(*) FROM payments p LEFT JOIN members m ON m.telegram_id = p.telegram_id WHERE {where}", args[0])
        return rows, total

    async def report_rows(self, start: datetime, end: datetime):
        """Payments that count in a period: approved ones by approval time, all others by submission time."""
        async with self._pool().acquire() as c:
            return await c.fetch("""SELECT p.*, m.username FROM payments p LEFT JOIN members m ON m.telegram_id = p.telegram_id
                WHERE (p.status = 'approved' AND p.reviewed_at >= $1 AND p.reviewed_at < $2)
                   OR (p.status <> 'approved' AND p.created_at >= $1 AND p.created_at < $2)
                ORDER BY COALESCE(p.reviewed_at, p.created_at)""", start, end)

    # ---- private channels (buyer-bound join-request links) ------------------
    async def paid_channel_ids(self) -> set[int]:
        async with self._pool().acquire() as c:
            rows = await c.fetch("SELECT DISTINCT channel_id FROM series WHERE channel_id IS NOT NULL")
        return {r["channel_id"] for r in rows}

    async def get_active_invite(self, telegram_id: int, series_id: int):
        async with self._pool().acquire() as c:
            return await c.fetchrow("""SELECT * FROM paid_invites WHERE telegram_id=$1 AND series_id=$2 AND NOT used AND expires_at > NOW()
                ORDER BY id DESC LIMIT 1""", telegram_id, series_id)

    async def save_invite(self, link: str, telegram_id: int, series_id: int, channel_id: int, expires_at: datetime) -> None:
        async with self._pool().acquire() as c:
            await c.execute("INSERT INTO paid_invites(invite_link,telegram_id,series_id,channel_id,expires_at) VALUES($1,$2,$3,$4,$5) ON CONFLICT DO NOTHING",
                            link, telegram_id, series_id, channel_id, expires_at)

    async def get_invite(self, link: str):
        async with self._pool().acquire() as c:
            return await c.fetchrow("SELECT * FROM paid_invites WHERE invite_link=$1", link)

    async def mark_invite_used(self, invite_id: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("UPDATE paid_invites SET used=TRUE WHERE id=$1", invite_id)

    # ---- audit log and announcement history ---------------------------------
    async def audit(self, actor_id: int, action: str, target: str = "", detail: str = "") -> None:
        async with self._pool().acquire() as c:
            await c.execute("INSERT INTO audit_log(actor_id,action,target,detail) VALUES($1,$2,$3,$4)", actor_id, action[:60], target[:80], detail[:500])

    async def audit_page(self, page: int, size: int):
        async with self._pool().acquire() as c:
            rows = await c.fetch("SELECT * FROM audit_log ORDER BY id DESC LIMIT $1 OFFSET $2", size, page * size)
            total = await c.fetchval("SELECT COUNT(*) FROM audit_log")
        return rows, total

    async def recent_broadcasts(self, limit: int = 10):
        async with self._pool().acquire() as c:
            return await c.fetch("SELECT id, text, audience, sent, failed, created_at FROM broadcasts ORDER BY id DESC LIMIT $1", limit)

    # ---- all-package series, free/paid seasons, settings -----------------
    async def all_package_series(self):
        """Visible series that are included in every package (BASIC, PREMIUM, VIP, VVIP)."""
        async with self._pool().acquire() as c:
            return await c.fetch("SELECT id,title FROM series WHERE all_packages AND visible ORDER BY sort_order, LOWER(title)")

    async def get_season(self, season_id: int):
        async with self._pool().acquire() as c:
            return await c.fetchrow("SELECT * FROM seasons WHERE id=$1", season_id)

    async def update_season_field(self, season_id: int, field: str, value: Any) -> None:
        if field not in {"access", "watch_url"}:
            raise ValueError("Unsupported season field")
        async with self._pool().acquire() as c:
            await c.execute(f"UPDATE seasons SET {field}=$2 WHERE id=$1", season_id, value)

    async def set_free_seasons(self, series_id: int, free_ids: list[int]) -> None:
        """Exactly the given seasons become FREE; every other season of the series becomes PAID."""
        async with self._pool().acquire() as c:
            await c.execute("UPDATE seasons SET access = CASE WHEN id = ANY($2::BIGINT[]) THEN 'free' ELSE 'paid' END WHERE series_id=$1",
                            series_id, list(free_ids))

    async def get_setting(self, key: str) -> str | None:
        async with self._pool().acquire() as c:
            return await c.fetchval("SELECT value FROM bot_settings WHERE key=$1", key)

    async def set_setting(self, key: str, value: str) -> None:
        async with self._pool().acquire() as c:
            await c.execute("INSERT INTO bot_settings(key,value) VALUES($1,$2) ON CONFLICT(key) DO UPDATE SET value=EXCLUDED.value", key, value)

    async def export_data(self) -> dict[str, Any]:
        async with self._pool().acquire() as c:
            data = {}
            for table in ("members", "series", "seasons", "purchases", "entitlements", "packages", "package_series", "favorites", "payments"):
                rows = await c.fetch(f"SELECT * FROM {table}")
                data[table] = [dict(r) for r in rows]
            return json.loads(json.dumps(data, default=lambda x: x.isoformat() if isinstance(x, datetime) else x))

    async def import_data(self, data: dict[str, Any]) -> dict[str, int]:
        required = {"members", "series", "seasons", "purchases", "entitlements"}
        if not isinstance(data, dict) or not required.issubset(data):
            raise ValueError("Backup must contain members, series, seasons, purchases and entitlements")
        counts = {}
        async with self._pool().acquire() as c:
            async with c.transaction():
                for table in ("members", "series", "seasons", "purchases", "entitlements"):
                    if not isinstance(data[table], list):
                        raise ValueError(f"Invalid {table} section")
                # Parent rows first; existing primary keys are retained and records are merged.
                for row in data["members"]:
                    await c.execute("""INSERT INTO members(telegram_id,username,first_name,last_name,language_code,joined_at,last_seen_at,channel_verified,channel_verified_at,account_status,notes,notify)
                    VALUES($1,$2,$3,$4,$5,COALESCE($6,NOW()),COALESCE($7,NOW()),$8,$9,$10,$11,$12) ON CONFLICT(telegram_id) DO UPDATE SET
                    username=EXCLUDED.username,first_name=EXCLUDED.first_name,last_name=EXCLUDED.last_name,
                    language_code=EXCLUDED.language_code,channel_verified=EXCLUDED.channel_verified,
                    account_status=EXCLUDED.account_status,notes=EXCLUDED.notes,notify=EXCLUDED.notify""",
                    row["telegram_id"],row.get("username"),row.get("first_name", ""),row.get("last_name", ""),row.get("language_code"),_dt(row.get("joined_at")),_dt(row.get("last_seen_at")),row.get("channel_verified",False),_dt(row.get("channel_verified_at")),row.get("account_status","active"),row.get("notes",""),bool(row.get("notify",True)))
                for row in data["series"]:
                    await c.execute("""INSERT INTO series(id,title,description,cover_file_id,availability,visible,sort_order,created_at,updated_at,all_packages)
                    VALUES($1,$2,$3,$4,$5,$6,$7,COALESCE($8,NOW()),COALESCE($9,NOW()),$10) ON CONFLICT(id) DO UPDATE SET title=EXCLUDED.title,description=EXCLUDED.description,cover_file_id=EXCLUDED.cover_file_id,availability=EXCLUDED.availability,visible=EXCLUDED.visible,sort_order=EXCLUDED.sort_order,all_packages=EXCLUDED.all_packages,updated_at=NOW()""",
                    row["id"],row["title"],row.get("description",""),row.get("cover_file_id"),row.get("availability","updating"),row.get("visible",True),row.get("sort_order",1000),_dt(row.get("created_at")),_dt(row.get("updated_at")),bool(row.get("all_packages",False)))
                for row in data["seasons"]:
                    await c.execute("""INSERT INTO seasons(id,series_id,season_name,description,sort_order,access,watch_url,created_at) VALUES($1,$2,$3,$4,$5,$6,$7,$8)
                    ON CONFLICT(id) DO UPDATE SET series_id=EXCLUDED.series_id,season_name=EXCLUDED.season_name,description=EXCLUDED.description,sort_order=EXCLUDED.sort_order,access=EXCLUDED.access,watch_url=EXCLUDED.watch_url,created_at=EXCLUDED.created_at""", row["id"],row["series_id"],row["season_name"],row.get("description",""),row.get("sort_order",1000),row.get("access") if row.get("access") in ("free","paid") else "paid",row.get("watch_url"),_dt(row.get("created_at")))
                for row in data.get("packages", []):
                    await c.execute("""INSERT INTO packages(code,name,price_mmk,description,sort_order,visible) VALUES($1,$2,$3,$4,$5,$6)
                    ON CONFLICT(code) DO UPDATE SET name=EXCLUDED.name,price_mmk=EXCLUDED.price_mmk,description=EXCLUDED.description,sort_order=EXCLUDED.sort_order,visible=EXCLUDED.visible""",
                    row["code"],row.get("name",row["code"].upper()),int(row.get("price_mmk",0)),row.get("description",""),row.get("sort_order",100),bool(row.get("visible",True)))
                for row in data.get("package_series", []):
                    await c.execute("INSERT INTO package_series(package_code,series_id) VALUES($1,$2) ON CONFLICT DO NOTHING", row["package_code"], row["series_id"])
                for row in data.get("favorites", []):
                    await c.execute("INSERT INTO favorites(telegram_id,series_id,created_at) VALUES($1,$2,COALESCE($3,NOW())) ON CONFLICT DO NOTHING",
                                    row["telegram_id"], row["series_id"], _dt(row.get("created_at")))
                for row in data.get("payments", []):
                    await c.execute("""INSERT INTO payments(id,telegram_id,kind,package_code,series_id,series_title,from_package,method,expected_mmk,amount_mmk,reference,receipt_date,receipt_file_id,receipt_kind,receipt_hash,status,warnings,note,customer_note,reviewed_by,reviewed_at,created_at)
                    VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,$20,$21,COALESCE($22,NOW())) ON CONFLICT(id) DO NOTHING""",
                    row["id"],row["telegram_id"],row["kind"],row["package_code"],row.get("series_id"),row.get("series_title",""),row.get("from_package"),row.get("method","kbz"),
                    int(row.get("expected_mmk",0)),int(row.get("amount_mmk",0)),row.get("reference",""),row.get("receipt_date",""),row.get("receipt_file_id"),row.get("receipt_kind","photo"),
                    row.get("receipt_hash",""),row.get("status","pending"),row.get("warnings",""),row.get("note",""),row.get("customer_note",""),row.get("reviewed_by"),_dt(row.get("reviewed_at")),_dt(row.get("created_at")))
                for row in data["purchases"]:
                    await c.execute("""INSERT INTO purchases(id,telegram_id,package_code,amount_mmk,payment_method,payment_reference,status,created_at,reviewed_at,reviewed_by,note)
                    VALUES($1,$2,$3,$4,$5,$6,$7,COALESCE($8,NOW()),$9,$10,$11) ON CONFLICT(id) DO NOTHING""", row["id"],row["telegram_id"],row["package_code"],row["amount_mmk"],row.get("payment_method","manual"),row.get("payment_reference"),row.get("status","pending"),_dt(row.get("created_at")),_dt(row.get("reviewed_at")),row.get("reviewed_by"),row.get("note",""))
                for row in data["entitlements"]:
                    await c.execute("""INSERT INTO entitlements(id,telegram_id,entitlement_type,entitlement_key,source_purchase_id,granted_at,revoked_at)
                    VALUES($1,$2,$3,$4,$5,COALESCE($6,NOW()),$7) ON CONFLICT(id) DO NOTHING""", row["id"],row["telegram_id"],row["entitlement_type"],row["entitlement_key"],row.get("source_purchase_id"),_dt(row.get("granted_at")),_dt(row.get("revoked_at")))
                for table in ("series", "seasons", "purchases", "entitlements", "payments"):
                    max_id = await c.fetchval(f"SELECT MAX(id) FROM {table}")
                    if max_id is None:
                        await c.execute("SELECT setval(pg_get_serial_sequence($1, 'id'), 1, false)", table)
                    else:
                        await c.execute("SELECT setval(pg_get_serial_sequence($1, 'id'), $2, true)", table, max_id)
                for table in required:
                    counts[table] = len(data[table])
        return counts
