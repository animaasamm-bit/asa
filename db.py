"""PostgreSQL persistence for the Animation by asa catalog bot."""
from __future__ import annotations

import json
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
CREATE INDEX IF NOT EXISTS purchases_member_idx ON purchases(telegram_id, created_at DESC);
CREATE INDEX IF NOT EXISTS entitlements_member_idx ON entitlements(telegram_id, revoked_at);
"""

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
    if value is None:
        return None
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value


class Database:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        self.pool = await asyncpg.create_pool(
            self.dsn, min_size=1, max_size=8, command_timeout=30
        )
        async with self.pool.acquire() as conn:
            await conn.execute(SCHEMA)
            for title, description, availability in SEED_SERIES:
                await conn.execute(
                    "INSERT INTO series(title, description, availability) VALUES($1,$2,$3) ON CONFLICT DO NOTHING",
                    title,
                    description,
                    availability,
                )

    async def close(self) -> None:
        if self.pool:
            await self.pool.close()

    def _pool(self) -> asyncpg.Pool:
        if not self.pool:
            raise RuntimeError("Database is not connected")
        return self.pool

    # ------------------------------------------------------------------ members

    async def upsert_member(self, user: Any) -> None:
        """Force-update profile. Only call when you actually need it."""
        async with self._pool().acquire() as c:
            await c.execute(
                """INSERT INTO members(telegram_id,username,first_name,last_name,language_code)
                   VALUES($1,$2,$3,$4,$5) ON CONFLICT(telegram_id) DO UPDATE SET
                     username=EXCLUDED.username,
                     first_name=EXCLUDED.first_name,
                     last_name=EXCLUDED.last_name,
                     language_code=EXCLUDED.language_code,
                     last_seen_at=NOW()""",
                user.id,
                user.username,
                user.first_name or "",
                user.last_name or "",
                user.language_code,
            )

    async def touch_member(self, user: Any) -> None:
        """Insert-if-missing and refresh last_seen_at at most once every 5 min."""
        async with self._pool().acquire() as c:
            await c.execute(
                """INSERT INTO members(telegram_id,username,first_name,last_name,language_code)
                   VALUES($1,$2,$3,$4,$5) ON CONFLICT(telegram_id) DO UPDATE SET
                     last_seen_at=NOW(),
                     username=EXCLUDED.username,
                     first_name=EXCLUDED.first_name,
                     last_name=EXCLUDED.last_name,
                     language_code=EXCLUDED.language_code
                   WHERE members.last_seen_at < NOW() - INTERVAL '5 minutes'""",
                user.id,
                user.username,
                user.first_name or "",
                user.last_name or "",
                user.language_code,
            )

    async def set_verified(self, telegram_id: int, verified: bool) -> None:
        async with self._pool().acquire() as c:
            await c.execute(
                "UPDATE members SET channel_verified=$2, "
                "channel_verified_at=CASE WHEN $2 THEN NOW() ELSE channel_verified_at END "
                "WHERE telegram_id=$1",
                telegram_id,
                verified,
            )

    async def member(self, telegram_id: int):
        async with self._pool().acquire() as c:
            return await c.fetchrow(
                "SELECT * FROM members WHERE telegram_id=$1", telegram_id
            )

    async def recent_purchases(self, telegram_id: int, limit: int = 10):
        async with self._pool().acquire() as c:
            return await c.fetch(
                "SELECT package_code,amount_mmk,status,created_at "
                "FROM purchases WHERE telegram_id=$1 "
                "ORDER BY created_at DESC LIMIT $2",
                telegram_id,
                limit,
            )

    async def active_entitlements(self, telegram_id: int):
        async with self._pool().acquire() as c:
            return await c.fetch(
                "SELECT entitlement_type,entitlement_key FROM entitlements "
                "WHERE telegram_id=$1 AND revoked_at IS NULL",
                telegram_id,
            )

    # ------------------------------------------------------------------ series

    async def list_series(
        self,
        page: int = 0,
        page_size: int = 6,
        search: str | None = None,
        include_hidden: bool = False,
    ):
        async with self._pool().acquire() as c:
            where = (
                "WHERE ($1 OR visible=TRUE) "
                "AND ($2::TEXT IS NULL OR title ILIKE '%' || $2 || '%')"
            )
            rows = await c.fetch(
                f"SELECT * FROM series {where} ORDER BY sort_order, LOWER(title) "
                f"LIMIT $3 OFFSET $4",
                include_hidden,
                search,
                page_size,
                page * page_size,
            )
            total = await c.fetchval(
                f"SELECT COUNT(*) FROM series {where}", include_hidden, search
            )
            return rows, total

    async def get_series(self, series_id: int):
        async with self._pool().acquire() as c:
            return await c.fetchrow("SELECT * FROM series WHERE id=$1", series_id)

    async def seasons(self, series_id: int):
        async with self._pool().acquire() as c:
            return await c.fetch(
                "SELECT * FROM seasons WHERE series_id=$1 ORDER BY sort_order,id",
                series_id,
            )

    async def create_series(
        self,
        title: str,
        description: str,
        availability: str,
        cover_file_id: str | None,
    ):
        async with self._pool().acquire() as c:
            return await c.fetchrow(
                "INSERT INTO series(title,description,availability,cover_file_id) "
                "VALUES($1,$2,$3,$4) RETURNING id",
                title,
                description,
                availability,
                cover_file_id,
            )

    async def update_series(self, sid: int, field: str, value: Any) -> None:
        allowed = {
            "title",
            "description",
            "availability",
            "cover_file_id",
            "visible",
            "sort_order",
        }
        if field not in allowed:
            raise ValueError("Unsupported series field")
        async with self._pool().acquire() as c:
            await c.execute(
                f"UPDATE series SET {field}=$2, updated_at=NOW() WHERE id=$1", sid, value
            )

    async def delete_series(self, sid: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("DELETE FROM series WHERE id=$1", sid)

    # ------------------------------------------------------------------ seasons

    async def add_season(self, sid: int, name: str, description: str = "") -> None:
        async with self._pool().acquire() as c:
            await c.execute(
                "INSERT INTO seasons(series_id,season_name,description,sort_order) "
                "VALUES($1,$2,$3,(SELECT COALESCE(MAX(sort_order),0)+10 FROM seasons WHERE series_id=$1)) "
                "ON CONFLICT(series_id,season_name) DO UPDATE SET description=EXCLUDED.description",
                sid,
                name,
                description,
            )

    async def update_season(self, season_id: int, name: str, description: str) -> None:
        async with self._pool().acquire() as c:
            await c.execute(
                "UPDATE seasons SET season_name=$2, description=$3 WHERE id=$1",
                season_id,
                name,
                description,
            )

    async def move_season(self, season_id: int, direction: str) -> None:
        if direction not in {"up", "down"}:
            raise ValueError("Invalid direction")
        async with self._pool().acquire() as c:
            current = await c.fetchrow(
                "SELECT series_id FROM seasons WHERE id=$1", season_id
            )
            if not current:
                return
            rows = await c.fetch(
                "SELECT id FROM seasons WHERE series_id=$1 ORDER BY sort_order,id",
                current["series_id"],
            )
            ids = [r["id"] for r in rows]
            if season_id not in ids:
                return
            index = ids.index(season_id)
            target = index - 1 if direction == "up" else index + 1
            if target < 0 or target >= len(ids):
                return
            ids[index], ids[target] = ids[target], ids[index]
            async with c.transaction():
                for position, sid in enumerate(ids, start=1):
                    await c.execute(
                        "UPDATE seasons SET sort_order=$2 WHERE id=$1", sid, position * 10
                    )

    async def remove_season(self, season_id: int) -> None:
        async with self._pool().acquire() as c:
            await c.execute("DELETE FROM seasons WHERE id=$1", season_id)

    # ------------------------------------------------------------------ backup

    async def export_data(self) -> dict[str, Any]:
        async with self._pool().acquire() as c:
            data = {}
            for table in ("members", "series", "seasons", "purchases", "entitlements"):
                rows = await c.fetch(f"SELECT * FROM {table}")
                data[table] = [dict(r) for r in rows]
            return json.loads(
                json.dumps(
                    data,
                    default=lambda x: x.isoformat() if isinstance(x, datetime) else x,
                )
            )

    async def import_data(self, data: dict[str, Any]) -> dict[str, int]:
        required = {"members", "series", "seasons", "purchases", "entitlements"}
        if not isinstance(data, dict) or not required.issubset(data):
            raise ValueError(
                "Backup must contain members, series, seasons, purchases and entitlements"
            )
        counts: dict[str, int] = {}
        async with self._pool().acquire() as c:
            async with c.transaction():
                for table in ("members", "series", "seasons", "purchases", "entitlements"):
                    if not isinstance(data[table], list):
                        raise ValueError(f"Invalid {table} section")

                for row in data["members"]:
                    await c.execute(
                        """INSERT INTO members(telegram_id,username,first_name,last_name,language_code,joined_at,last_seen_at,channel_verified,channel_verified_at,account_status,notes)
                           VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) ON CONFLICT(telegram_id) DO UPDATE SET
                             username=EXCLUDED.username,
                             first_name=EXCLUDED.first_name,
                             last_name=EXCLUDED.last_name,
                             language_code=EXCLUDED.language_code,
                             channel_verified=EXCLUDED.channel_verified,
                             account_status=EXCLUDED.account_status,
                             notes=EXCLUDED.notes""",
                        row["telegram_id"],
                        row.get("username"),
                        row.get("first_name", ""),
                        row.get("last_name", ""),
                        row.get("language_code"),
                        _dt(row.get("joined_at")),
                        _dt(row.get("last_seen_at")),
                        row.get("channel_verified", False),
                        _dt(row.get("channel_verified_at")),
                        row.get("account_status", "active"),
                        row.get("notes", ""),
                    )

                for row in data["series"]:
                    await c.execute(
                        """INSERT INTO series(id,title,description,cover_file_id,availability,visible,sort_order,created_at,updated_at)
                           VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9) ON CONFLICT(id) DO UPDATE SET
                             title=EXCLUDED.title,
                             description=EXCLUDED.description,
                             cover_file_id=EXCLUDED.cover_file_id,
                             availability=EXCLUDED.availability,
                             visible=EXCLUDED.visible,
                             sort_order=EXCLUDED.sort_order,
                             updated_at=NOW()""",
                        row["id"],
                        row["title"],
                        row.get("description", ""),
                        row.get("cover_file_id"),
                        row.get("availability", "updating"),
                        row.get("visible", True),
                        row.get("sort_order", 1000),
                        _dt(row.get("created_at")),
                        _dt(row.get("updated_at")),
                    )

                for row in data["seasons"]:
                    await c.execute(
                        """INSERT INTO seasons(id,series_id,season_name,description,sort_order)
                           VALUES($1,$2,$3,$4,$5) ON CONFLICT(id) DO UPDATE SET
                             series_id=EXCLUDED.series_id,
                             season_name=EXCLUDED.season_name,
                             description=EXCLUDED.description,
                             sort_order=EXCLUDED.sort_order""",
                        row["id"],
                        row["series_id"],
                        row["season_name"],
                        row.get("description", ""),
                        row.get("sort_order", 1000),
                    )

                for row in data["purchases"]:
                    await c.execute(
                        """INSERT INTO purchases(id,telegram_id,package_code,amount_mmk,payment_method,payment_reference,status,created_at,reviewed_at,reviewed_by,note)
                           VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) ON CONFLICT(id) DO UPDATE SET
                             status=EXCLUDED.status,
                             reviewed_at=EXCLUDED.reviewed_at,
                             reviewed_by=EXCLUDED.reviewed_by,
                             note=EXCLUDED.note""",
                        row["id"],
                        row["telegram_id"],
                        row["package_code"],
                        row["amount_mmk"],
                        row.get("payment_method", "manual"),
                        row.get("payment_reference"),
                        row.get("status", "pending"),
                        _dt(row.get("created_at")),
                        _dt(row.get("reviewed_at")),
                        row.get("reviewed_by"),
                        row.get("note", ""),
                    )

                for row in data["entitlements"]:
                    await c.execute(
                        """INSERT INTO entitlements(id,telegram_id,entitlement_type,entitlement_key,source_purchase_id,granted_at,revoked_at)
                           VALUES($1,$2,$3,$4,$5,$6,$7) ON CONFLICT(id) DO UPDATE SET
                             revoked_at=EXCLUDED.revoked_at""",
                        row["id"],
                        row["telegram_id"],
                        row["entitlement_type"],
                        row["entitlement_key"],
                        row.get("source_purchase_id"),
                        _dt(row.get("granted_at")),
                        _dt(row.get("revoked_at")),
                    )

                for table in ("series", "seasons", "purchases", "entitlements"):
                    max_id = await c.fetchval(f"SELECT MAX(id) FROM {table}")
                    if max_id is None:
                        await c.execute(
                            "SELECT setval(pg_get_serial_sequence($1, 'id'), 1, false)", table
                        )
                    else:
                        await c.execute(
                            "SELECT setval(pg_get_serial_sequence($1, 'id'), $2, true)",
                            table,
                            max_id,
                        )

                for table in required:
                    counts[table] = len(data[table])
        return counts
