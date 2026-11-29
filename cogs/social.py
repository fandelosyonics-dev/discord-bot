import os, random, time, datetime, json
import discord, aiohttp
from discord import app_commands
from discord.ext import commands, tasks
import aiosqlite

DB = os.getenv("DB_PATH", "bot.db")
adm = app_commands.default_permissions

SCHEMA = """
CREATE TABLE IF NOT EXISTS shop(id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER, name TEXT, price INTEGER, role_id INTEGER);
CREATE TABLE IF NOT EXISTS inventory(guild_id INTEGER, user_id INTEGER, item_id INTEGER, qty INTEGER DEFAULT 1, PRIMARY KEY(guild_id,user_id,item_id));
CREATE TABLE IF NOT EXISTS rep(guild_id INTEGER, user_id INTEGER, points INTEGER DEFAULT 0, last_given REAL DEFAULT 0, PRIMARY KEY(guild_id,user_id));
CREATE TABLE IF NOT EXISTS birthdays(guild_id INTEGER, user_id INTEGER, day INTEGER, month INTEGER, PRIMARY KEY(guild_id,user_id));
CREATE TABLE IF NOT EXISTS social_cfg(guild_id INTEGER PRIMARY KEY, verify_role INTEGER, bday_ch INTEGER, last_bday TEXT);
"""

class VerifyView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="Verificarme", emoji="✅", style=discord.ButtonStyle.success, custom_id="verify_btn")
    async def v(self, i: discord.Interaction, b):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT verify_role FROM social_cfg WHERE guild_id=?", (i.guild.id,)); r = await c.fetchone()
        role = i.guild.get_role(r[0]) if r and r[0] else None
        if not role: return await i.response.send_message("Verificación no configurada.", ephemeral=True)
        if role in i.user.roles: return await i.response.send_message("Ya estás verificado.", ephemeral=True)
        try: await i.user.add_roles(role); await i.response.send_message("✅ ¡Verificado! Bienvenido.", ephemeral=True)
        except discord.Forbidden: await i.response.send_message("No puedo dar ese rol (mi rol debe estar más arriba).", ephemeral=True)

async def eco_get(db, g, u):
    c = await db.execute("SELECT coins FROM economy WHERE guild_id=? AND user_id=?", (g, u)); r = await c.fetchone(); return r[0] if r else 0
async def eco_add(db, g, u, n):
    await db.execute("INSERT OR IGNORE INTO economy(guild_id,user_id) VALUES(?,?)", (g, u))
    await db.execute("UPDATE economy SET coins=coins+? WHERE guild_id=? AND user_id=?", (n, g, u))

class Social(commands.Cog):
    def __init__(self, bot): self.bot = bot
    async def cog_load(self):
        async with aiosqlite.connect(DB) as db: await db.executescript(SCHEMA); await db.commit()
        self.bot.add_view(VerifyView()); self.bday_loop.start()
    async def cog_unload(self): self.bday_loop.cancel()

    # ---------- Tienda ----------
    @app_commands.command(description="Añadir artículo a la tienda (admin). Opcional: rol que da")
    @adm(administrator=True)
    async def tienda_add(self, i: discord.Interaction, nombre: str, precio: app_commands.Range[int, 1, 10**9], rol: discord.Role = None):
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT INTO shop(guild_id,name,price,role_id) VALUES(?,?,?,?)", (i.guild.id, nombre[:50], precio, rol.id if rol else None)); await db.commit()
        await i.response.send_message(f"🛒 **{nombre}** añadido por {precio} 🪙")

    @app_commands.command(description="Quitar artículo de la tienda por ID (admin)")
    @adm(administrator=True)
    async def tienda_quitar(self, i: discord.Interaction, id: int):
        async with aiosqlite.connect(DB) as db:
            await db.execute("DELETE FROM shop WHERE id=? AND guild_id=?", (id, i.guild.id)); await db.commit()
        await i.response.send_message("🗑️ Quitado.")

    @app_commands.command(description="Ver la tienda")
    async def tienda(self, i: discord.Interaction):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT id,name,price,role_id FROM shop WHERE guild_id=?", (i.guild.id,)); rows = await c.fetchall()
        txt = "\n".join(f"`#{r[0]}` **{r[1]}** — {r[2]} 🪙" + (f" (da <@&{r[3]}>)" if r[3] else "") for r in rows) or "La tienda está vacía."
        await i.response.send_message(embed=discord.Embed(title="🛒 Tienda", description=txt + "\n\nCompra con `/comprar id`", color=0x2ECC71))

    @app_commands.command(description="Comprar un artículo por ID")
    async def comprar(self, i: discord.Interaction, id: int):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT name,price,role_id FROM shop WHERE id=? AND guild_id=?", (id, i.guild.id)); it = await c.fetchone()
            if not it: return await i.response.send_message("Ese artículo no existe.", ephemeral=True)
            if await eco_get(db, i.guild.id, i.user.id) < it[1]: return await i.response.send_message("No te alcanzan las monedas.", ephemeral=True)
            if it[2] and (role := i.guild.get_role(it[2])):
                try: await i.user.add_roles(role)
                except discord.Forbidden: return await i.response.send_message("No puedo dar ese rol; no se cobró nada.", ephemeral=True)
            await eco_add(db, i.guild.id, i.user.id, -it[1])
            await db.execute("INSERT INTO inventory VALUES(?,?,?,1) ON CONFLICT(guild_id,user_id,item_id) DO UPDATE SET qty=qty+1", (i.guild.id, i.user.id, id))
            await db.commit()
        await i.response.send_message(f"✅ Compraste **{it[0]}** por {it[1]} 🪙")

    @app_commands.command(description="Ver tu inventario")
    async def inventario(self, i: discord.Interaction):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT s.name,v.qty FROM inventory v JOIN shop s ON s.id=v.item_id WHERE v.guild_id=? AND v.user_id=?", (i.guild.id, i.user.id)); rows = await c.fetchall()
        await i.response.send_message("🎒 " + (", ".join(f"{n} x{q}" for n, q in rows) or "Tu inventario está vacío."))

    # ---------- Economía extra ----------
    @app_commands.command(description="Intentar robar monedas (40% de éxito, cada 30 min)")
    @app_commands.checks.cooldown(1, 1800, key=lambda i: (i.guild_id, i.user.id))
    async def robar(self, i: discord.Interaction, usuario: discord.Member):
        if usuario.bot or usuario == i.user: return await i.response.send_message("No puedes.", ephemeral=True)
        async with aiosqlite.connect(DB) as db:
            v, me = await eco_get(db, i.guild.id, usuario.id), await eco_get(db, i.guild.id, i.user.id)
            if v < 100: return await i.response.send_message("Esa persona está en la ruina.", ephemeral=True)
            if random.random() < 0.4:
                n = random.randint(1, max(1, v // 4)); await eco_add(db, i.guild.id, usuario.id, -n); await eco_add(db, i.guild.id, i.user.id, n)
                msg = f"🦹 Le robaste **{n}** 🪙 a {usuario.mention}"
            else:
                n = min(me, 50); await eco_add(db, i.guild.id, i.user.id, -n); msg = f"🚔 Te atraparon y pagas multa de **{n}** 🪙"
            await db.commit()
        await i.response.send_message(msg)

    @app_commands.command(description="Ruleta: apuesta a rojo, negro o verde")
    @app_commands.choices(color=[app_commands.Choice(name=c, value=c) for c in ("rojo", "negro", "verde")])
    async def ruleta(self, i: discord.Interaction, color: app_commands.Choice[str], cantidad: app_commands.Range[int, 1, 10**6]):
        async with aiosqlite.connect(DB) as db:
            if await eco_get(db, i.guild.id, i.user.id) < cantidad: return await i.response.send_message("No tienes tanto.", ephemeral=True)
            n = random.randint(0, 36); res = "verde" if n == 0 else "rojo" if n % 2 else "negro"
            mult = 14 if res == "verde" else 2
            gan = cantidad * (mult - 1) if res == color.value else -cantidad
            await eco_add(db, i.guild.id, i.user.id, gan); await db.commit()
        await i.response.send_message(f"🎡 Salió **{n} {res}**. " + (f"¡Ganaste {gan} 🪙!" if gan > 0 else f"Perdiste {cantidad} 🪙."))

    @app_commands.command(description="Dar un punto de reputación (1 cada 12 h)")
    async def rep(self, i: discord.Interaction, usuario: discord.Member):
        if usuario.bot or usuario == i.user: return await i.response.send_message("No puedes.", ephemeral=True)
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT OR IGNORE INTO rep(guild_id,user_id) VALUES(?,?)", (i.guild.id, i.user.id))
            c = await db.execute("SELECT last_given FROM rep WHERE guild_id=? AND user_id=?", (i.guild.id, i.user.id)); last = (await c.fetchone())[0]
            if time.time() - last < 43200: return await i.response.send_message(f"⏳ Podrás dar rep <t:{int(last + 43200)}:R>.", ephemeral=True)
            await db.execute("UPDATE rep SET last_given=? WHERE guild_id=? AND user_id=?", (time.time(), i.guild.id, i.user.id))
            await db.execute("INSERT OR IGNORE INTO rep(guild_id,user_id) VALUES(?,?)", (i.guild.id, usuario.id))
            await db.execute("UPDATE rep SET points=points+1 WHERE guild_id=? AND user_id=?", (i.guild.id, usuario.id)); await db.commit()
        await i.response.send_message(f"⭐ {i.user.mention} dio +1 rep a {usuario.mention}")

    @app_commands.command(description="Ranking de reputación")
    async def top_rep(self, i: discord.Interaction):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT user_id,points FROM rep WHERE guild_id=? AND points>0 ORDER BY points DESC LIMIT 10", (i.guild.id,)); rows = await c.fetchall()
        await i.response.send_message(embed=discord.Embed(title="⭐ Top reputación", description="\n".join(f"**{n}.** <@{u}> — {p}" for n, (u, p) in enumerate(rows, 1)) or "Vacío", color=0xF1C40F))

    # ---------- Verificación ----------
    @app_commands.command(description="Crear panel de verificación con botón y rol")
    @adm(administrator=True)
    async def panel_verificacion(self, i: discord.Interaction, rol: discord.Role):
        if rol >= i.guild.me.top_role or rol.managed: return await i.response.send_message("Mi rol debe estar por encima de ese rol.", ephemeral=True)
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT OR IGNORE INTO social_cfg(guild_id) VALUES(?)", (i.guild.id,))
            await db.execute("UPDATE social_cfg SET verify_role=? WHERE guild_id=?", (rol.id, i.guild.id)); await db.commit()
        await i.channel.send(embed=discord.Embed(title="✅ Verificación", description="Pulsa el botón para acceder al servidor.", color=0x57F287), view=VerifyView())
        await i.response.send_message("Panel creado.", ephemeral=True)

    # ---------- Cumpleaños ----------
    @app_commands.command(description="Registrar tu cumpleaños")
    async def cumple(self, i: discord.Interaction, dia: app_commands.Range[int, 1, 31], mes: app_commands.Range[int, 1, 12]):
        try: datetime.date(2024, mes, dia)
        except ValueError: return await i.response.send_message("Fecha inválida.", ephemeral=True)
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT OR REPLACE INTO birthdays VALUES(?,?,?,?)", (i.guild.id, i.user.id, dia, mes)); await db.commit()
        await i.response.send_message(f"🎂 Guardado: {dia:02d}/{mes:02d}")

    @app_commands.command(description="Próximos cumpleaños")
    async def cumples(self, i: discord.Interaction):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT user_id,day,month FROM birthdays WHERE guild_id=?", (i.guild.id,)); rows = await c.fetchall()
        t = datetime.date.today()
        def nxt(d, m):
            try: x = datetime.date(t.year, m, d)
            except ValueError: x = datetime.date(t.year, 3, 1)
            return x if x >= t else x.replace(year=t.year + 1)
        rows = sorted(rows, key=lambda r: nxt(r[1], r[2]))[:10]
        await i.response.send_message(embed=discord.Embed(title="🎂 Próximos cumpleaños", description="\n".join(f"<@{u}> — {d:02d}/{m:02d}" for u, d, m in rows) or "Nadie registrado. Usa /cumple", color=0xE91E63))

    @app_commands.command(description="Canal donde se felicita los cumpleaños")
    @adm(administrator=True)
    async def config_cumples(self, i: discord.Interaction, canal: discord.TextChannel):
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT OR IGNORE INTO social_cfg(guild_id) VALUES(?)", (i.guild.id,))
            await db.execute("UPDATE social_cfg SET bday_ch=? WHERE guild_id=?", (canal.id, i.guild.id)); await db.commit()
        await i.response.send_message(f"✅ Felicitaciones en {canal.mention}")

    @tasks.loop(minutes=30)
    async def bday_loop(self):
        t = datetime.date.today(); today = t.isoformat()
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT guild_id,bday_ch,last_bday FROM social_cfg WHERE bday_ch IS NOT NULL"); cfgs = await c.fetchall()
            for g, ch, last in cfgs:
                if last == today: continue
                c = await db.execute("SELECT user_id FROM birthdays WHERE guild_id=? AND day=? AND month=?", (g, t.day, t.month)); us = [x[0] for x in await c.fetchall()]
                channel = self.bot.get_channel(ch)
                if channel and us: await channel.send("🎉🎂 ¡Feliz cumpleaños " + ", ".join(f"<@{u}>" for u in us) + "!")
                await db.execute("UPDATE social_cfg SET last_bday=? WHERE guild_id=?", (today, g))
            await db.commit()
    @bday_loop.before_loop
    async def _w(self): await self.bot.wait_until_ready()

    # ---------- Utilidades ----------
    @app_commands.command(description="Clima de una ciudad")
    async def clima(self, i: discord.Interaction, ciudad: str):
        await i.response.defer()
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
                async with s.get(f"https://wttr.in/{ciudad}?format=j1&lang=es") as r: d = await r.json(content_type=None)
            cur = d["current_condition"][0]; area = d["nearest_area"][0]["areaName"][0]["value"]
            desc = (cur.get("lang_es") or cur["weatherDesc"])[0]["value"]
            e = discord.Embed(title=f"🌤️ Clima en {area}", description=desc, color=0x3498DB)
            e.add_field(name="Temperatura", value=f"{cur['temp_C']} °C (sensación {cur['FeelsLikeC']} °C)")
            e.add_field(name="Humedad", value=f"{cur['humidity']}%"); e.add_field(name="Viento", value=f"{cur['windspeedKmph']} km/h")
            await i.followup.send(embed=e)
        except Exception: await i.followup.send("No pude obtener el clima de esa ciudad.")

    @app_commands.command(description="Enviar un mensaje con formato embed (admin)")
    @adm(manage_messages=True)
    async def embed(self, i: discord.Interaction, titulo: str, texto: str, color: str = "5865F2"):
        try: c = int(color.lstrip("#"), 16)
        except ValueError: c = 0x5865F2
        await i.channel.send(embed=discord.Embed(title=titulo, description=texto, color=c)); await i.response.send_message("✅", ephemeral=True)

    @app_commands.command(description="Ver tu perfil completo")
    async def perfil(self, i: discord.Interaction, usuario: discord.Member = None):
        u = usuario or i.user
        async with aiosqlite.connect(DB) as db:
            coins = await eco_get(db, i.guild.id, u.id)
            c = await db.execute("SELECT xp FROM xp WHERE guild_id=? AND user_id=?", (i.guild.id, u.id)); r = await c.fetchone(); xp = r[0] if r else 0
            c = await db.execute("SELECT points FROM rep WHERE guild_id=? AND user_id=?", (i.guild.id, u.id)); r = await c.fetchone(); rp = r[0] if r else 0
            c = await db.execute("SELECT COUNT(*) FROM warns WHERE guild_id=? AND user_id=?", (i.guild.id, u.id)); w = (await c.fetchone())[0]
        e = discord.Embed(title=f"Perfil de {u.display_name}", color=u.color); e.set_thumbnail(url=u.display_avatar.url)
        e.add_field(name="🪙 Monedas", value=coins); e.add_field(name="⭐ Nivel", value=f"{int((xp/100)**0.5)} ({xp} XP)")
        e.add_field(name="👍 Rep", value=rp); e.add_field(name="⚠️ Warns", value=w)
        await i.response.send_message(embed=e)

    @app_commands.command(description="Mover a todos de un canal de voz a otro (admin)")
    @adm(move_members=True)
    async def mover_voz(self, i: discord.Interaction, desde: discord.VoiceChannel, hacia: discord.VoiceChannel):
        await i.response.defer(ephemeral=True)
        for m in list(desde.members):
            try: await m.move_to(hacia)
            except discord.HTTPException: pass
        await i.followup.send("✅ Movidos.")

    @app_commands.command(description="Limpiar el canal completo clonándolo (admin)")
    @adm(administrator=True)
    async def clon_canal(self, i: discord.Interaction):
        await i.response.send_message("♻️ Limpiando…", ephemeral=True)
        ch = await i.channel.clone(); await i.channel.delete(); await ch.send("♻️ Canal limpiado.")

async def setup(bot): await bot.add_cog(Social(bot))
