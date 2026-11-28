# Animation by asa — Catalog Bot

A separate Telegram catalog bot. It does not connect to or modify `asa_manager_bot`.

## Included

- Burmese/English mixed customer interface with mandatory `@Animationbyasa` membership gate.
- Visual series catalog with cover images, descriptions, seasons, availability labels, pagination and search.
- Admin panel to add/edit titles, descriptions, cover images, availability, visibility, sorting and seasons (including season edits and reordering); series deletion requires confirmation.
- PostgreSQL persistence for Telegram members, catalog, seasons, purchases and entitlements.
- Daily JSON backups to a persistent Railway Volume, plus admin-triggered export/import for portability between future bot instances. Imports merge records by stable database IDs and Telegram user IDs.
- Seed catalog of 29 titles. Availability is set to `Updating` unless the supplied audit identified a clearer state; no unknown access status is invented.

## Deploy on Railway

1. Create a new Railway project/service for this bot. Do not reuse the existing `asa_manager_bot` service.
2. Add a Railway PostgreSQL database to the new project (or connect to a separately managed PostgreSQL database).
3. Set variables from `.env.example`: `BOT_TOKEN`, `ADMIN_IDS`, `DATABASE_URL`, `CHANNEL_ID`, and `CHANNEL_URL`.
4. Add a Railway Volume mounted at `/app/data` so automatic backups survive service restarts/redeployments.
5. Add the new bot as an administrator in `@Animationbyasa` so Telegram membership checks work reliably.
6. Deploy this directory using the included Dockerfile. The service runs `python main.py` as a worker.

## Environment variables

- `BOT_TOKEN`: token from BotFather for the new catalog bot.
- `ADMIN_IDS`: comma-separated numeric Telegram IDs. Never use usernames for admin authorization.
- `DATABASE_URL`: PostgreSQL connection URL. Use Railway's internal/private URL when the bot and database are in the same Railway project.
- `CHANNEL_ID`: defaults to `@Animationbyasa`.
- `CHANNEL_URL`: defaults to `https://t.me/Animationbyasa`.

## Database portability

The bot's database schema is initialized automatically. The bot writes a daily JSON backup to `/app/data/backups` (keeps the latest seven by default). Also use Admin panel → Export database to download a JSON backup. In a replacement bot, configure the same `DATABASE_URL` to share the same data, or use Admin panel → Import database to merge a prior export. Keep backups outside the Railway service as well. A new bot token does not transfer Telegram records by itself; the shared database or import is what preserves them.

The export contains personal Telegram account metadata and purchase history. Store it securely and share it only with trusted administrators.

## Notes / current scope

- This is a catalog and member-record system, not a payment processor. Purchase rows and entitlements are represented in the database schema for future/admin workflows; payment approval UI and automated package granting are not yet implemented.
- The initial 29 entries have empty descriptions and no cover images until an administrator fills them in. This avoids inventing catalog copy or artwork.
- Admins are configured by Telegram numeric ID. The bot owner must provide their own ID in `ADMIN_IDS` before deployment.
- Membership verification requires the bot to be an administrator in the required channel. If Telegram cannot verify membership, access remains locked rather than being granted on a failed check.
