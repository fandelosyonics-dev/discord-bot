import os, random, time, datetime, asyncio
import discord
from discord import app_commands
from discord.ext import commands, tasks
import aiosqlite, json
from utils import get_setting, init_settings
from dotenv import load_dotenv
from activity_server import create_activity_app
from aiohttp import web

load_dotenv()
DB = os.getenv("DB_PATH", "bot.db")
os.makedirs(os.path.dirname(os.path.abspath(DB)), exist_ok=True)
intents = discord.Intents.default()
intents.members = True
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ---------- DB ----------
async def init_db():
    async with aiosqlite.connect(DB) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.executescript("""
        CREATE TABLE IF NOT EXISTS config(guild_id INTEGER PRIMARY KEY, welcome_ch INTEGER, log_ch INTEGER, autorole INTEGER, ticket_cat INTEGER);
        CREATE TABLE IF NOT EXISTS economy(guild_id INTEGER, user_id INTEGER, coins INTEGER DEFAULT 0, last_daily REAL DEFAULT 0, PRIMARY KEY(guild_id,user_id));
        CREATE TABLE IF NOT EXISTS warns(id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER, user_id INTEGER, reason TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS xp(guild_id INTEGER, user_id INTEGER, xp INTEGER DEFAULT 0, PRIMARY KEY(guild_id,user_id));
        CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, channel_id INTEGER, text TEXT, at REAL);
        """)
        await db.commit()

async def sync_commands_preserving_entry_point():
    """Sync this bot's commands one by one so Discord's Activity Entry Point stays intact.

    Discord rejects bulk overwrite requests if an application has an Entry Point command.
    We upsert the bot's own commands individually and remove only obsolete standard commands.
    """
    app_id = bot.application_id
    if app_id is None:
        raise RuntimeError("Discord application ID is not available yet")

    local_payloads = [command.to_dict(bot.tree) for command in bot.tree._get_all_commands()]
    remote = await bot.tree.fetch_commands()
    remote_by_key = {(command.name, int(command.type.value)): command for command in remote}
    wanted_keys = {(payload["name"], int(payload.get("type", 1))) for payload in local_payloads}
    updated = created = removed = preserved = 0

    # Free command slots first and remove stale legacy commands. Never touch the
    # special Activity Entry Point (type 4), which caused the old bulk-sync error.
    for command in remote:
        ctype = int(command.type.value)
        if ctype == 4:
            preserved += 1
        elif (command.name, ctype) not in wanted_keys:
            key = (command.name, ctype)
            try:
                await command.delete()
                removed += 1
            except discord.NotFound:
                # Another Railway replica may have removed the same stale entry.
                pass
            remote_by_key.pop(key, None)

    for payload in local_payloads:
        key = (payload["name"], int(payload.get("type", 1)))
        patch = {k: v for k, v in payload.items() if k != "type"}
        existing = remote_by_key.get(key)
        if existing is not None:
            try:
                await bot.http.edit_global_command(app_id, existing.id, patch)
                updated += 1
                continue
            except discord.NotFound:
                # A concurrent replica deleted/replaced it; re-fetch this one.
                remote_now = await bot.tree.fetch_commands()
                existing = next((c for c in remote_now if (c.name, int(c.type.value)) == key), None)
                if existing is not None:
                    try:
                        await bot.http.edit_global_command(app_id, existing.id, patch)
                        updated += 1
                        continue
                    except discord.NotFound:
                        pass
        try:
            await bot.http.upsert_global_command(app_id, payload)
            created += 1
        except discord.HTTPException as e:
            # Another replica may have created this command between our fetch
            # and POST. Resolve by fetching it and applying the intended payload.
            if e.status != 400:
                raise
            remote_now = await bot.tree.fetch_commands()
            existing = next((c for c in remote_now if (c.name, int(c.type.value)) == key), None)
            if existing is None:
                raise
            await bot.http.edit_global_command(app_id, existing.id, patch)
            updated += 1

    return updated, created, removed, preserved

async def get_cfg(gid):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT welcome_ch,log_ch,autorole,ticket_cat FROM config WHERE guild_id=?", (gid,))
        r = await c.fetchone()
    return r or (None, None, None, None)

async def set_cfg(gid, field, val):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR IGNORE INTO config(guild_id) VALUES(?)", (gid,))
        await db.execute(f"UPDATE config SET {field}=? WHERE guild_id=?", (val, gid))
        await db.commit()

async def log(guild, embed):
    ch_id = (await get_cfg(guild.id))[1]
    ch = guild.get_channel(ch_id) if ch_id else None
    if ch: await ch.send(embed=embed)

async def coins(gid, uid):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT coins FROM economy WHERE guild_id=? AND user_id=?", (gid, uid))
        r = await c.fetchone()
    return r[0] if r else 0

async def add_coins(gid, uid, n):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR IGNORE INTO economy(guild_id,user_id) VALUES(?,?)", (gid, uid))
        await db.execute("UPDATE economy SET coins=coins+? WHERE guild_id=? AND user_id=?", (n, gid, uid))
        await db.commit()

# ---------- Presencia ----------
async def update_rotating_presence():
    mode = getattr(bot, "_presence_mode", 0)
    if mode == 0:
        # Discord's cached member_count is per guild; members present in several
        # servers may be counted more than once in this combined membership total.
        users = sum(guild.member_count or 0 for guild in bot.guilds)
        activity_text = f"{users:,} usuarios | /help"
    else:
        activity_text = f"{len(bot.guilds):,} servidores | /help"
    await bot.change_presence(
        status=discord.Status.dnd,
        activity=discord.Activity(type=discord.ActivityType.watching, name=activity_text),
    )

@tasks.loop(seconds=20)
async def rotate_presence():
    bot._presence_mode = 1 - getattr(bot, "_presence_mode", 0)
    await update_rotating_presence()

# ---------- Eventos ----------
@bot.event
async def on_ready():
    if getattr(bot, "_ready_done", False): return
    bot._ready_done = True
    await init_db(); await init_settings()
    try:
        updated, created, removed, preserved = await sync_commands_preserving_entry_point()
        print(f"Comandos globales sincronizados individualmente: {updated} actualizados, {created} creados, {removed} obsoletos eliminados; {preserved} Entry Point preservado(s).")
    except Exception as e:
        print(f"ERROR: no se pudieron sincronizar todos los comandos slash. Detalle: {e!r}")
    if not check_reminders.is_running(): check_reminders.start()
    bot._presence_mode = 0
    await update_rotating_presence()
    if not rotate_presence.is_running(): rotate_presence.start()
    print(f"Conectado como {bot}")

@bot.event
async def on_member_join(m):
    w, _, role, _ = await get_cfg(m.guild.id)
    if role and (r := m.guild.get_role(role)):
        try: await m.add_roles(r)
        except discord.Forbidden: pass
    if w and (ch := m.guild.get_channel(w)):
        custom = await get_setting(m.guild.id, "welcome_msg")
        txt = custom.format(user=m.mention, server=m.guild.name, count=m.guild.member_count) if custom else f"Hola {m.mention}, ya somos **{m.guild.member_count}** miembros."
        e = discord.Embed(title="¡Bienvenido/a! 🎉", description=txt, color=0x57F287)
        e.set_thumbnail(url=m.display_avatar.url)
        await ch.send(embed=e)

@bot.event
async def on_member_remove(m):
    await log(m.guild, discord.Embed(description=f"👋 {m} salió del servidor.", color=0xED4245))

@bot.event
async def on_message_delete(msg):
    if msg.guild and not msg.author.bot:
        e = discord.Embed(title="Mensaje borrado", description=msg.content or "(sin texto)", color=0xFEE75C)
        e.set_author(name=str(msg.author), icon_url=msg.author.display_avatar.url)
        e.add_field(name="Canal", value=msg.channel.mention)
        await log(msg.guild, e)

_xp_cd = {}
@bot.event
async def on_message(msg):
    if msg.author.bot or not msg.guild: return
    k = (msg.guild.id, msg.author.id)
    if time.time() - _xp_cd.get(k, 0) > 60:
        _xp_cd[k] = time.time()
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT OR IGNORE INTO xp(guild_id,user_id) VALUES(?,?)", k)
            c = await db.execute("SELECT xp FROM xp WHERE guild_id=? AND user_id=?", k); old = (await c.fetchone())[0]
            new = old + random.randint(10, 20)
            await db.execute("UPDATE xp SET xp=? WHERE guild_id=? AND user_id=?", (new, *k))
            await db.commit()
        lo, ln = int((old / 100) ** 0.5), int((new / 100) ** 0.5)
        if ln > lo:
            chid = int(await get_setting(msg.guild.id, "level_ch", 0) or 0)
            ch = msg.guild.get_channel(chid) if chid else msg.channel
            try: await ch.send(f"🎉 {msg.author.mention} subió al **nivel {ln}**")
            except discord.HTTPException: pass
            roles = json.loads(await get_setting(msg.guild.id, "level_roles", "{}"))
            for lvl, rid in roles.items():
                if int(lvl) <= ln and (r := msg.guild.get_role(rid)) and r not in msg.author.roles:
                    try: await msg.author.add_roles(r)
                    except discord.Forbidden: pass
    await bot.process_commands(msg)

# ---------- Ayuda ----------
# ---------- Moderación ----------
mod = app_commands.default_permissions
def hierarchy_ok(i, t):
    return t != i.guild.owner and (i.user == i.guild.owner or i.user.top_role > t.top_role)

@bot.tree.command(description="Expulsar a un usuario")
@mod(kick_members=True)
async def kick(i: discord.Interaction, usuario: discord.Member, razon: str = "Sin razón"):
    if not hierarchy_ok(i, usuario): return await i.response.send_message("No puedes sobre ese usuario.", ephemeral=True)
    await usuario.kick(reason=razon)
    await i.response.send_message(f"👢 {usuario} expulsado. Razón: {razon}")
    await log(i.guild, discord.Embed(description=f"👢 {usuario} expulsado por {i.user}: {razon}", color=0xED4245))

@bot.tree.command(description="Banear a un usuario")
@mod(ban_members=True)
async def ban(i: discord.Interaction, usuario: discord.Member, razon: str = "Sin razón"):
    if not hierarchy_ok(i, usuario): return await i.response.send_message("No puedes sobre ese usuario.", ephemeral=True)
    await usuario.ban(reason=razon)
    await i.response.send_message(f"🔨 {usuario} baneado. Razón: {razon}")
    await log(i.guild, discord.Embed(description=f"🔨 {usuario} baneado por {i.user}: {razon}", color=0xED4245))

@bot.tree.command(description="Desbanear por ID")
@mod(ban_members=True)
async def unban(i: discord.Interaction, user_id: str):
    try:
        await i.guild.unban(discord.Object(id=int(user_id)))
        await i.response.send_message("✅ Usuario desbaneado.")
    except Exception:
        await i.response.send_message("No pude desbanear (ID inválido o no está baneado).", ephemeral=True)

@bot.tree.command(description="Aislar temporalmente (minutos)")
@mod(moderate_members=True)
async def timeout(i: discord.Interaction, usuario: discord.Member, minutos: app_commands.Range[int, 1, 40320], razon: str = "Sin razón"):
    if not hierarchy_ok(i, usuario): return await i.response.send_message("No puedes sobre ese usuario.", ephemeral=True)
    await usuario.timeout(datetime.timedelta(minutes=minutos), reason=razon)
    await i.response.send_message(f"🔇 {usuario.mention} aislado {minutos} min. Razón: {razon}")

@bot.tree.command(description="Quitar aislamiento")
@mod(moderate_members=True)
async def untimeout(i: discord.Interaction, usuario: discord.Member):
    await usuario.timeout(None)
    await i.response.send_message(f"🔊 {usuario.mention} ya puede hablar.")

@bot.tree.command(description="Advertir a un usuario")
@mod(moderate_members=True)
async def warn(i: discord.Interaction, usuario: discord.Member, razon: str):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT INTO warns(guild_id,user_id,reason,ts) VALUES(?,?,?,?)", (i.guild.id, usuario.id, razon, time.time()))
        c = await db.execute("SELECT COUNT(*) FROM warns WHERE guild_id=? AND user_id=?", (i.guild.id, usuario.id))
        n = (await c.fetchone())[0]
        await db.commit()
    await i.response.send_message(f"⚠️ {usuario.mention} advertido ({n} en total). Razón: {razon}")
    if n >= 3:
        try:
            await usuario.timeout(datetime.timedelta(hours=1), reason="3 advertencias")
            await i.followup.send(f"{usuario.mention} llegó a 3 warns: aislado 1 hora.")
        except discord.Forbidden: pass

@bot.tree.command(description="Ver advertencias")
@mod(moderate_members=True)
async def warns(i: discord.Interaction, usuario: discord.Member):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT id,reason,ts FROM warns WHERE guild_id=? AND user_id=?", (i.guild.id, usuario.id))
        rows = await c.fetchall()
    if not rows: return await i.response.send_message("Sin advertencias ✅")
    txt = "\n".join(f"`#{r[0]}` <t:{int(r[2])}:d> — {r[1]}" for r in rows)
    await i.response.send_message(embed=discord.Embed(title=f"Warns de {usuario}", description=txt, color=0xFEE75C))

@bot.tree.command(description="Borrar advertencias de un usuario")
@mod(moderate_members=True)
async def clearwarns(i: discord.Interaction, usuario: discord.Member):
    async with aiosqlite.connect(DB) as db:
        await db.execute("DELETE FROM warns WHERE guild_id=? AND user_id=?", (i.guild.id, usuario.id)); await db.commit()
    await i.response.send_message("🧹 Advertencias borradas.")

@bot.tree.command(description="Borrar mensajes")
@mod(manage_messages=True)
async def clear(i: discord.Interaction, cantidad: app_commands.Range[int, 1, 100]):
    await i.response.defer(ephemeral=True)
    d = await i.channel.purge(limit=cantidad)
    await i.followup.send(f"🗑️ {len(d)} mensajes borrados.", ephemeral=True)

@bot.tree.command(description="Modo lento (segundos, 0 = off)")
@mod(manage_channels=True)
async def slowmode(i: discord.Interaction, segundos: app_commands.Range[int, 0, 21600]):
    await i.channel.edit(slowmode_delay=segundos)
    await i.response.send_message(f"🐢 Modo lento: {segundos}s")

# ---------- Config ----------
@bot.tree.command(description="Canal de bienvenida")
@mod(administrator=True)
async def config_bienvenida(i: discord.Interaction, canal: discord.TextChannel):
    await set_cfg(i.guild.id, "welcome_ch", canal.id); await i.response.send_message(f"✅ Bienvenidas en {canal.mention}")

@bot.tree.command(description="Canal de logs")
@mod(administrator=True)
async def config_logs(i: discord.Interaction, canal: discord.TextChannel):
    await set_cfg(i.guild.id, "log_ch", canal.id); await i.response.send_message(f"✅ Logs en {canal.mention}")

@bot.tree.command(description="Rol automático al entrar")
@mod(administrator=True)
async def config_autorol(i: discord.Interaction, rol: discord.Role):
    await set_cfg(i.guild.id, "autorole", rol.id); await i.response.send_message(f"✅ Autorol: {rol.mention}")

@bot.tree.command(description="Enviar un anuncio")
@mod(administrator=True)
async def anunciar(i: discord.Interaction, canal: discord.TextChannel, titulo: str, mensaje: str):
    await canal.send(embed=discord.Embed(title=titulo, description=mensaje, color=0x5865F2))
    await i.response.send_message("📢 Enviado.", ephemeral=True)

# ---------- Economía ----------
@bot.tree.command(description="Ver tu saldo")
async def balance(i: discord.Interaction, usuario: discord.Member = None):
    u = usuario or i.user
    await i.response.send_message(f"🪙 {u.display_name} tiene **{await coins(i.guild.id, u.id)}** monedas.")

@bot.tree.command(description="Recompensa diaria")
async def daily(i: discord.Interaction):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR IGNORE INTO economy(guild_id,user_id) VALUES(?,?)", (i.guild.id, i.user.id))
        c = await db.execute("SELECT last_daily FROM economy WHERE guild_id=? AND user_id=?", (i.guild.id, i.user.id))
        last = (await c.fetchone())[0]
        if time.time() - last < 86400:
            return await i.response.send_message(f"⏳ Vuelve <t:{int(last + 86400)}:R>.", ephemeral=True)
        await db.execute("UPDATE economy SET last_daily=?, coins=coins+200 WHERE guild_id=? AND user_id=?", (time.time(), i.guild.id, i.user.id))
        await db.commit()
    await i.response.send_message("🎁 Recibiste **200** monedas.")

@bot.tree.command(description="Trabaja por monedas (cada 1 hora)")
@app_commands.checks.cooldown(1, 3600, key=lambda i: (i.guild_id, i.user.id))
async def trabajar(i: discord.Interaction):
    n = random.randint(50, 150); await add_coins(i.guild.id, i.user.id, n)
    await i.response.send_message(f"💼 Trabajaste y ganaste **{n}** monedas.")

@bot.tree.command(description="Regalar monedas")
async def dar(i: discord.Interaction, usuario: discord.Member, cantidad: app_commands.Range[int, 1, 1000000]):
    if usuario.bot or usuario == i.user:
        return await i.response.send_message("No se puede.", ephemeral=True)
    async with aiosqlite.connect(DB) as db:
        cur = await db.execute("UPDATE economy SET coins=coins-? WHERE guild_id=? AND user_id=? AND coins>=?", (cantidad, i.guild.id, i.user.id, cantidad))
        if cur.rowcount == 0:
            return await i.response.send_message("No tienes suficientes monedas.", ephemeral=True)
        await db.execute("INSERT OR IGNORE INTO economy(guild_id,user_id) VALUES(?,?)", (i.guild.id, usuario.id))
        await db.execute("UPDATE economy SET coins=coins+? WHERE guild_id=? AND user_id=?", (cantidad, i.guild.id, usuario.id))
        await db.commit()
    await i.response.send_message(f"💸 Diste {cantidad} monedas a {usuario.mention}.")

@bot.tree.command(description="Apuesta: 50% de duplicar")
async def apostar(i: discord.Interaction, cantidad: app_commands.Range[int, 1, 1000000]):
    if await coins(i.guild.id, i.user.id) < cantidad:
        return await i.response.send_message("No tienes suficiente.", ephemeral=True)
    win = random.random() < 0.5
    await add_coins(i.guild.id, i.user.id, cantidad if win else -cantidad)
    await i.response.send_message(f"🎰 {'¡Ganaste' if win else 'Perdiste'} **{cantidad}** monedas!")

@bot.tree.command(description="Ranking de monedas")
async def top_monedas(i: discord.Interaction):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT user_id,coins FROM economy WHERE guild_id=? ORDER BY coins DESC LIMIT 10", (i.guild.id,))
        rows = await c.fetchall()
    txt = "\n".join(f"**{n}.** <@{u}> — {c} 🪙" for n, (u, c) in enumerate(rows, 1)) or "Vacío"
    await i.response.send_message(embed=discord.Embed(title="🏆 Top monedas", description=txt, color=0xF1C40F))

# ---------- Niveles ----------
def level(xp): return int((xp / 100) ** 0.5)

@bot.tree.command(description="Tu nivel y XP")
async def rango(i: discord.Interaction, usuario: discord.Member = None):
    u = usuario or i.user
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT xp FROM xp WHERE guild_id=? AND user_id=?", (i.guild.id, u.id))
        r = await c.fetchone()
    xp = r[0] if r else 0
    await i.response.send_message(f"⭐ {u.display_name}: nivel **{level(xp)}** ({xp} XP)")

@bot.tree.command(description="Ranking de XP")
async def top_xp(i: discord.Interaction):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT user_id,xp FROM xp WHERE guild_id=? ORDER BY xp DESC LIMIT 10", (i.guild.id,))
        rows = await c.fetchall()
    txt = "\n".join(f"**{n}.** <@{u}> — nivel {level(x)} ({x} XP)" for n, (u, x) in enumerate(rows, 1)) or "Vacío"
    await i.response.send_message(embed=discord.Embed(title="🏆 Top XP", description=txt, color=0x9B59B6))

# ---------- Diversión ----------
@bot.tree.command(name="8ball", description="Pregúntale a la bola mágica")
async def eightball(i: discord.Interaction, pregunta: str):
    r = random.choice(["Sí", "No", "Probablemente", "Ni de broma", "Pregunta luego", "Claro que sí", "Dudoso", "Sin duda"])
    await i.response.send_message(f"🎱 **{pregunta}**\n{r}")

@bot.tree.command(description="Tirar un dado")
async def dado(i: discord.Interaction, caras: app_commands.Range[int, 2, 1000] = 6):
    await i.response.send_message(f"🎲 Salió **{random.randint(1, caras)}**")

@bot.tree.command(description="Cara o cruz")
async def moneda(i: discord.Interaction):
    await i.response.send_message(f"🪙 {random.choice(['Cara', 'Cruz'])}")

@bot.tree.command(description="Elige entre opciones separadas por coma")
async def elegir(i: discord.Interaction, opciones: str):
    o = [x.strip() for x in opciones.split(",") if x.strip()]
    await i.response.send_message(f"🤔 Elijo: **{random.choice(o)}**" if o else "Dame opciones.")

@bot.tree.command(description="eStO eS uN mEmE")
async def meme_texto(i: discord.Interaction, texto: str):
    await i.response.send_message("".join(c.upper() if n % 2 else c.lower() for n, c in enumerate(texto)))

@bot.tree.command(description="Piedra, papel o tijera")
@app_commands.choices(jugada=[app_commands.Choice(name=x, value=x) for x in ["piedra", "papel", "tijera"]])
async def ppt(i: discord.Interaction, jugada: app_commands.Choice[str]):
    b = random.choice(["piedra", "papel", "tijera"]); j = jugada.value
    win = {"piedra": "tijera", "papel": "piedra", "tijera": "papel"}
    res = "Empate 🤝" if b == j else "¡Ganaste! 🎉" if win[j] == b else "Perdiste 😈"
    await i.response.send_message(f"Tú: {j} | Yo: {b}\n{res}")

# ---------- Utilidad ----------
@bot.tree.command(description="Latencia")
async def ping(i: discord.Interaction):
    await i.response.send_message(f"🏓 {round(bot.latency * 1000)} ms")

@bot.tree.command(description="Ver avatar")
async def avatar(i: discord.Interaction, usuario: discord.Member = None):
    u = usuario or i.user
    e = discord.Embed(title=f"Avatar de {u.display_name}"); e.set_image(url=u.display_avatar.url)
    await i.response.send_message(embed=e)

@bot.tree.command(description="Info de usuario")
async def userinfo(i: discord.Interaction, usuario: discord.Member = None):
    u = usuario or i.user
    e = discord.Embed(title=str(u), color=u.color); e.set_thumbnail(url=u.display_avatar.url)
    e.add_field(name="ID", value=u.id)
    e.add_field(name="Cuenta creada", value=discord.utils.format_dt(u.created_at, "R"))
    e.add_field(name="Se unió", value=discord.utils.format_dt(u.joined_at, "R"))
    e.add_field(name="Roles", value=" ".join(r.mention for r in u.roles[1:]) or "Ninguno", inline=False)
    await i.response.send_message(embed=e)

@bot.tree.command(description="Info del servidor")
async def serverinfo(i: discord.Interaction):
    g = i.guild
    e = discord.Embed(title=g.name, color=0x5865F2)
    if g.icon: e.set_thumbnail(url=g.icon.url)
    e.add_field(name="Miembros", value=g.member_count); e.add_field(name="Canales", value=len(g.channels))
    e.add_field(name="Roles", value=len(g.roles)); e.add_field(name="Dueño", value=g.owner.mention)
    e.add_field(name="Creado", value=discord.utils.format_dt(g.created_at, "D"))
    await i.response.send_message(embed=e)

@bot.tree.command(description="Crear encuesta (opciones separadas por coma, máx 9)")
async def encuesta(i: discord.Interaction, pregunta: str, opciones: str):
    o = [x.strip() for x in opciones.split(",") if x.strip()][:9]
    if len(o) < 2: return await i.response.send_message("Mínimo 2 opciones.", ephemeral=True)
    nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]
    e = discord.Embed(title=f"📊 {pregunta}", description="\n".join(f"{nums[n]} {t}" for n, t in enumerate(o)), color=0x3498DB)
    await i.response.send_message(embed=e)
    m = await i.original_response()
    for n in range(len(o)): await m.add_reaction(nums[n])

@bot.tree.command(description="Recordatorio, ej: 30m, 2h, 1d")
async def recordar(i: discord.Interaction, tiempo: str, texto: str):
    try: secs = int(tiempo[:-1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[tiempo[-1]]
    except Exception: return await i.response.send_message("Formato: 30m, 2h, 1d", ephemeral=True)
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT INTO reminders(user_id,channel_id,text,at) VALUES(?,?,?,?)", (i.user.id, i.channel_id, texto, time.time() + secs)); await db.commit()
    await i.response.send_message(f"⏰ Te aviso <t:{int(time.time() + secs)}:R>.")

@tasks.loop(seconds=20)
async def check_reminders():
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT id,user_id,channel_id,text FROM reminders WHERE at<=?", (time.time(),))
        rows = await c.fetchall()
        for r in rows: await db.execute("DELETE FROM reminders WHERE id=?", (r[0],))
        await db.commit()
    for _, uid, chid, text in rows:
        ch = bot.get_channel(chid)
        if ch: await ch.send(f"⏰ <@{uid}> recordatorio: {text}")

# ---------- Errores ----------
@bot.tree.error
async def on_err(i: discord.Interaction, err):
    if isinstance(err, app_commands.CommandOnCooldown):
        msg = f"⏳ Espera {int(err.retry_after // 60)} min."
    elif isinstance(err, app_commands.MissingPermissions):
        msg = "No tienes permisos."
    elif isinstance(err, app_commands.CheckFailure):
        return
    else:
        msg = "Algo salió mal."; print("Error en comando:", repr(err))
    try:
        if i.response.is_done(): await i.followup.send(msg, ephemeral=True)
        else: await i.response.send_message(msg, ephemeral=True)
    except discord.HTTPException: pass

# ---------- Solo en servidores + errores de comandos ----------
async def _guild_only(i: discord.Interaction):
    if i.guild is None:
        await i.response.send_message("Este comando solo funciona en un servidor.", ephemeral=True)
        return False
    return True
bot.tree.interaction_check = _guild_only

@bot.event
async def on_error(event, *args, **kwargs):
    import traceback; traceback.print_exc()

async def main():
    token = os.getenv("DISCORD_TOKEN", "").strip().strip('"').strip("'")
    if not token:
        raise SystemExit("Falta DISCORD_TOKEN. Crea el archivo .env o la variable de entorno.")

    # Railway already routes the Activity domain to port 19132. Serve the game
    # and the Discord bot in the same process so the Activity URL is always live.
    port = int(os.getenv("ACTIVITY_PORT", os.getenv("PORT", "19132")))
    runner = web.AppRunner(create_activity_app())
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Activity TecnoBot Snake disponible en HTTP, puerto {port}")

    try:
        async with bot:
            for ext in ("cogs.extras", "cogs.tickets", "cogs.more", "cogs.social", "cogs.mejoras", "cogs.pack50"):
                try: await bot.load_extension(ext)
                except Exception as e: print(f"No pude cargar {ext}: {e!r}")
            await bot.start(token)
    finally:
        await runner.cleanup()

if __name__ == "__main__":
    import traceback
    try:
        asyncio.run(main())
    except discord.PrivilegedIntentsRequired:
        raise SystemExit("Activa 'Server Members Intent' y 'Message Content Intent' en discord.com/developers → Bot.")
    except discord.LoginFailure:
        raise SystemExit("Token inválido. Revisa DISCORD_TOKEN (¿lo reseteaste? usa el nuevo).")
    except KeyboardInterrupt:
        pass
