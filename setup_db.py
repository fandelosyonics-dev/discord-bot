"""Crea la base de datos con todas las tablas. El bot también lo hace solo al arrancar.
Uso: python setup_db.py   (usa DB_PATH si existe, si no ./bot.db)"""
import os, asyncio, aiosqlite
from dotenv import load_dotenv
load_dotenv()
DB = os.getenv("DB_PATH", "bot.db")
os.makedirs(os.path.dirname(os.path.abspath(DB)), exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS config(guild_id INTEGER PRIMARY KEY, welcome_ch INTEGER, log_ch INTEGER, autorole INTEGER, ticket_cat INTEGER);
CREATE TABLE IF NOT EXISTS economy(guild_id INTEGER, user_id INTEGER, coins INTEGER DEFAULT 0, last_daily REAL DEFAULT 0, PRIMARY KEY(guild_id,user_id));
CREATE TABLE IF NOT EXISTS warns(id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER, user_id INTEGER, reason TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS xp(guild_id INTEGER, user_id INTEGER, xp INTEGER DEFAULT 0, PRIMARY KEY(guild_id,user_id));
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, channel_id INTEGER, text TEXT, at REAL);
CREATE TABLE IF NOT EXISTS tcfg(guild_id INTEGER PRIMARY KEY, staff_role INTEGER, log_ch INTEGER, category INTEGER);
CREATE TABLE IF NOT EXISTS tickets(channel_id INTEGER PRIMARY KEY, guild_id INTEGER, owner_id INTEGER, claimed_by INTEGER, kind TEXT, created REAL);
CREATE TABLE IF NOT EXISTS giveaways(message_id INTEGER PRIMARY KEY, channel_id INTEGER, prize TEXT, winners INTEGER, ends REAL, ended INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS gw_entries(message_id INTEGER, user_id INTEGER, PRIMARY KEY(message_id,user_id));
CREATE TABLE IF NOT EXISTS star_cfg(guild_id INTEGER PRIMARY KEY, channel_id INTEGER, threshold INTEGER DEFAULT 3);
CREATE TABLE IF NOT EXISTS stars(message_id INTEGER PRIMARY KEY);
CREATE INDEX IF NOT EXISTS idx_warns_user ON warns(guild_id,user_id);
CREATE INDEX IF NOT EXISTS idx_xp_rank ON xp(guild_id,xp DESC);
CREATE INDEX IF NOT EXISTS idx_eco_rank ON economy(guild_id,coins DESC);
CREATE INDEX IF NOT EXISTS idx_rem_at ON reminders(at);
"""

async def main():
    async with aiosqlite.connect(DB) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.executescript(SCHEMA); await db.commit()
        c = await db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
        print(f"Base de datos lista en {os.path.abspath(DB)}\nTablas:", ", ".join(r[0] for r in await c.fetchall()))
asyncio.run(main())
