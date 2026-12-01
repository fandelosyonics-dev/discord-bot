import os, aiosqlite
DB = os.getenv("DB_PATH", "bot.db")

async def init_settings():
    async with aiosqlite.connect(DB) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS settings(guild_id INTEGER, key TEXT, value TEXT, PRIMARY KEY(guild_id,key))")
        await db.commit()

async def get_setting(gid, key, default=None):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT value FROM settings WHERE guild_id=? AND key=?", (gid, key)); r = await c.fetchone()
    return r[0] if r else default

async def set_setting(gid, key, value):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT INTO settings VALUES(?,?,?) ON CONFLICT(guild_id,key) DO UPDATE SET value=excluded.value", (gid, key, str(value)))
        await db.commit()

async def all_settings(key):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT guild_id,value FROM settings WHERE key=?", (key,)); return await c.fetchall()

async def log_channel_id(gid):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT log_ch FROM config WHERE guild_id=?", (gid,)); r = await c.fetchone()
    return r[0] if r else None
