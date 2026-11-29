# Animation by asa — Catalog Bot

A separate Telegram catalog bot. It does not connect to or modify `asa_manager_bot`.

## What customers see

- `/start` opens a welcome picture with a short Burmese message and four buttons: **Series စာရင်း**, **ရှာဖွေရန်**, **Package များ**, **ကျွန်ုပ်၏ အကောင့်**.
- People who have not joined `@Animationbyasa` see the same welcome picture with **Channel Join ရန်** and **စစ်ဆေးမည်** buttons instead.
- Everything happens in one message that changes in place (no long chat history): catalog with paging, search with paging, series card with cover image, packages, account.
- Telegram Premium emoji are shown in headings and on every button. If Telegram refuses them, the bot automatically shows normal emoji instead of breaking.

## Admin panel (English)

`/admin` or the **Admin panel** button: add/edit series (title, description, cover, availability buttons, show/hide, sort order), seasons (add, edit, reorder, delete with confirmation), delete series (with confirmation), export/import database. `/emojis` previews the Premium emoji set with numbers.

## Files

| File | Purpose |
|---|---|
| `main.py` | startup, customer screens, daily backup |
| `admin.py` | admin panel |
| `ui.py` | settings, buttons, screen rendering, channel check |
| `texts.py` | **all Burmese wording** — edit text here |
| `emoji.py` | Premium emoji handling |
| `db.py` | PostgreSQL storage |
| `file_0000…png` | welcome picture (must stay next to `main.py`) |

## Deploy on Railway

1. Create a new Railway project/service for this bot. Do not reuse the existing `asa_manager_bot` service.
2. Add a Railway PostgreSQL database to the new project (or connect to a separately managed PostgreSQL database).
3. Set variables from `.env.example`: at least `BOT_TOKEN`, `ADMIN_IDS`, `DATABASE_URL`, `CHANNEL_ID`, `CHANNEL_URL`.
4. Add a Railway Volume mounted at `/app/data` so automatic backups survive restarts.
5. Add the bot as an administrator in `@Animationbyasa` so membership checks work.
6. Deploy this directory using the included Dockerfile. The service runs `python main.py` as a worker.

## Environment variables

- `BOT_TOKEN`, `ADMIN_IDS` (numeric IDs only), `DATABASE_URL`, `CHANNEL_ID`, `CHANNEL_URL` — as before.
- `WELCOME_IMAGE` — welcome picture file name (default `file_00000000fce88207828570e564df940b.png`).
- `CONTACT_URL` — link behind the "Contact admin" button on the Packages screen (empty = no button).
- `EMOJI_SET` — Premium emoji set link or name (default `tgmacicons`). `USE_CUSTOM_EMOJI=false` turns it off.
- `EMOJI_MAP` — optional, e.g. `home=12,search=7`; numbers come from `/emojis`.
- `BACKUP_DIR`, `BACKUP_RETENTION` — backup folder and how many to keep.

## Premium emoji

Requirement: the Telegram account that owns the bot in BotFather must have Telegram Premium.
At startup the bot reads the emoji set, so no emoji IDs are needed. Each button/heading has a *role* (home, search, back …) and is matched to an emoji in the set with the same base emoji. Roles without a match keep the normal emoji. Send `/emojis` to the bot (as admin) to see which emoji were chosen and the numbers of all emoji in the set, then use `EMOJI_MAP` to pick different ones. Any emoji an admin types in a series description is upgraded automatically if the set contains it.

## Database portability

The schema is initialised automatically. A daily JSON backup is written to `/app/data/backups` (latest seven kept; a restart does not create an extra backup if one is under 6 hours old). Admin panel → Export database downloads a JSON backup; Import merges a prior export. Keep backups outside Railway as well; they contain personal Telegram account metadata and purchase history.

The starter catalog of 29 titles is created only once, in an empty catalog. Deleted or renamed series are not brought back on restart.

## Notes / current scope

- This is a catalog and member-record system, not a payment processor. Purchase rows and entitlements exist in the schema; payment approval and automatic package granting are not implemented yet. Package prices on the Packages screen are text in `texts.py`.
- A member with `account_status = 'blocked'` is refused. (`restricted` is stored but not used yet.)
- Membership verification requires the bot to be an administrator in the channel. If Telegram cannot verify membership, access stays locked. A successful check is remembered for 5 minutes.
