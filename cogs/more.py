import os
import random, time, re, datetime
import discord
from discord import app_commands
from discord.ext import commands, tasks
import aiosqlite

DB = os.getenv("DB_PATH", "bot.db")

class RoleButton(discord.ui.DynamicItem[discord.ui.Button], template=r"rb:(?P<id>[0-9]+)"):
    def __init__(self, role_id, label="Rol"):
        super().__init__(discord.ui.Button(label=label, style=discord.ButtonStyle.primary, custom_id=f"rb:{role_id}"))
        self.role_id = role_id
    @classmethod
    async def from_custom_id(cls, interaction, item, match): return cls(int(match["id"]))
    async def callback(self, i: discord.Interaction):
        r = i.guild.get_role(self.role_id)
        if not r: return await i.response.send_message("Ese rol ya no existe.", ephemeral=True)
        try:
            if r in i.user.roles: await i.user.remove_roles(r); m = f"➖ Rol {r.name} quitado."
            else: await i.user.add_roles(r); m = f"➕ Rol {r.name} añadido."
        except discord.Forbidden: m = "No puedo dar ese rol (mi rol debe estar más arriba)."
        await i.response.send_message(m, ephemeral=True)

class RoleView(discord.ui.View):
    def __init__(self, roles=()):
        super().__init__(timeout=None)
        for r in roles: self.add_item(RoleButton(r.id, r.name))

def parse_dur(t):
    m = re.fullmatch(r"(\d+)([smhd])", t.strip().lower())
    return int(m[1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m[2]] if m else None

class GiveawayView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="Participar", emoji="🎉", style=discord.ButtonStyle.success, custom_id="gw_join")
    async def join(self, i, b):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT ended FROM giveaways WHERE message_id=?", (i.message.id,)); r = await c.fetchone()
            if not r or r[0]: return await i.response.send_message("Este sorteo ya terminó.", ephemeral=True)
            c = await db.execute("SELECT 1 FROM gw_entries WHERE message_id=? AND user_id=?", (i.message.id, i.user.id))
            if await c.fetchone():
                await db.execute("DELETE FROM gw_entries WHERE message_id=? AND user_id=?", (i.message.id, i.user.id)); m = "Saliste del sorteo."
            else:
                await db.execute("INSERT INTO gw_entries VALUES(?,?)", (i.message.id, i.user.id)); m = "🎉 ¡Estás participando!"
            await db.commit()
        await i.response.send_message(m, ephemeral=True)

class More(commands.Cog):
    def __init__(self, bot): self.bot = bot
    async def cog_load(self):
        async with aiosqlite.connect(DB) as db:
            await db.executescript("""
            CREATE TABLE IF NOT EXISTS giveaways(message_id INTEGER PRIMARY KEY, channel_id INTEGER, prize TEXT, winners INTEGER, ends REAL, ended INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS gw_entries(message_id INTEGER, user_id INTEGER, PRIMARY KEY(message_id,user_id));
            CREATE TABLE IF NOT EXISTS star_cfg(guild_id INTEGER PRIMARY KEY, channel_id INTEGER, threshold INTEGER DEFAULT 3);
            CREATE TABLE IF NOT EXISTS stars(message_id INTEGER PRIMARY KEY);
            """); await db.commit()
        self.bot.add_view(GiveawayView()); self.bot.add_dynamic_items(RoleButton); self.gw_loop.start()
        # restaurar paneles de roles
    async def cog_unload(self): self.gw_loop.cancel()

    # ---------- Sorteos ----------
    @app_commands.command(description="Crear un sorteo (duración: 30m, 2h, 1d)")
    @app_commands.default_permissions(manage_guild=True)
    async def sorteo(self, i: discord.Interaction, premio: str, duracion: str, ganadores: app_commands.Range[int, 1, 20] = 1):
        s = parse_dur(duracion)
        if not s: return await i.response.send_message("Duración inválida. Ej: 30m, 2h, 1d", ephemeral=True)
        end = time.time() + s
        e = discord.Embed(title=f"🎁 {premio}", description=f"Pulsa el botón para participar.\nTermina {discord.utils.format_dt(datetime.datetime.fromtimestamp(end), 'R')}\nGanadores: **{ganadores}**\nOrganiza: {i.user.mention}", color=0xF1C40F)
        await i.response.send_message(embed=e, view=GiveawayView()); m = await i.original_response()
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT INTO giveaways VALUES(?,?,?,?,?,0)", (m.id, i.channel_id, premio, ganadores, end)); await db.commit()

    @app_commands.command(description="Terminar un sorteo ahora (ID del mensaje)")
    @app_commands.default_permissions(manage_guild=True)
    async def sorteo_terminar(self, i: discord.Interaction, mensaje_id: str):
        await i.response.send_message("Terminando…", ephemeral=True)
        await self.finish(int(mensaje_id))

    @app_commands.command(description="Repetir ganador de un sorteo terminado")
    @app_commands.default_permissions(manage_guild=True)
    async def sorteo_reroll(self, i: discord.Interaction, mensaje_id: str):
        await i.response.send_message("🔁 Sorteando de nuevo…", ephemeral=True); await self.finish(int(mensaje_id), force=True)

    async def finish(self, mid, force=False):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT channel_id,prize,winners,ended FROM giveaways WHERE message_id=?", (mid,)); r = await c.fetchone()
            if not r or (r[3] and not force): return
            c = await db.execute("SELECT user_id FROM gw_entries WHERE message_id=?", (mid,)); users = [x[0] for x in await c.fetchall()]
            await db.execute("UPDATE giveaways SET ended=1 WHERE message_id=?", (mid,)); await db.commit()
        ch = self.bot.get_channel(r[0])
        if not ch: return
        win = random.sample(users, min(r[2], len(users)))
        txt = "🏆 Ganador(es): " + ", ".join(f"<@{w}>" for w in win) if win else "Nadie participó 😢"
        await ch.send(f"🎉 Sorteo **{r[1]}** terminado\n{txt}")
        try:
            m = await ch.fetch_message(mid); v = GiveawayView(); [setattr(x, "disabled", True) for x in v.children]; await m.edit(view=v)
        except discord.HTTPException: pass

    @tasks.loop(seconds=15)
    async def gw_loop(self):
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT message_id FROM giveaways WHERE ended=0 AND ends<=?", (time.time(),)); ids = [x[0] for x in await c.fetchall()]
        for m in ids: await self.finish(m)

    # ---------- Roles por botón ----------
    @app_commands.command(description="Panel de roles con botones (hasta 5 roles)")
    @app_commands.default_permissions(manage_roles=True)
    async def panel_roles(self, i: discord.Interaction, titulo: str, rol1: discord.Role, rol2: discord.Role = None, rol3: discord.Role = None, rol4: discord.Role = None, rol5: discord.Role = None):
        roles = [r for r in (rol1, rol2, rol3, rol4, rol5) if r]
        if any(r >= i.guild.me.top_role or r.managed for r in roles):
            return await i.response.send_message("Mi rol debe estar por encima de esos roles.", ephemeral=True)
        await i.channel.send(embed=discord.Embed(title=titulo, description="Pulsa un botón para ponerte o quitarte el rol.", color=0x5865F2), view=RoleView(roles))
        await i.response.send_message("✅ Panel creado.", ephemeral=True)

    # ---------- Starboard ----------
    @app_commands.command(description="Activar starboard: mensajes con ⭐ van a este canal")
    @app_commands.default_permissions(administrator=True)
    async def starboard(self, i: discord.Interaction, canal: discord.TextChannel, minimo: app_commands.Range[int, 1, 50] = 3):
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT OR REPLACE INTO star_cfg VALUES(?,?,?)", (i.guild.id, canal.id, minimo)); await db.commit()
        await i.response.send_message(f"⭐ Starboard en {canal.mention} con mínimo {minimo}.")

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, p: discord.RawReactionActionEvent):
        if str(p.emoji) != "⭐" or not p.guild_id: return
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT channel_id,threshold FROM star_cfg WHERE guild_id=?", (p.guild_id,)); cfg = await c.fetchone()
            if not cfg or p.channel_id == cfg[0]: return
            c = await db.execute("SELECT 1 FROM stars WHERE message_id=?", (p.message_id,))
            if await c.fetchone(): return
            msg = await self.bot.get_channel(p.channel_id).fetch_message(p.message_id)
            r = discord.utils.get(msg.reactions, emoji="⭐")
            if not r or r.count < cfg[1]: return
            await db.execute("INSERT INTO stars VALUES(?)", (p.message_id,)); await db.commit()
        e = discord.Embed(description=msg.content or "", color=0xF1C40F, timestamp=msg.created_at)
        e.set_author(name=str(msg.author), icon_url=msg.author.display_avatar.url)
        if msg.attachments: e.set_image(url=msg.attachments[0].url)
        e.add_field(name="Original", value=f"[Ir al mensaje]({msg.jump_url})")
        await self.bot.get_channel(cfg[0]).send(f"⭐ **{r.count}** | {msg.channel.mention}", embed=e)

    # ---------- Sugerencias, mascotas, extras ----------
    @app_commands.command(description="Mensaje privado a un usuario desde el bot (admin)")
    @app_commands.default_permissions(administrator=True)
    async def mensaje_dm(self, i: discord.Interaction, usuario: discord.Member, texto: str):
        try: await usuario.send(f"📩 Mensaje de **{i.guild.name}**: {texto}"); await i.response.send_message("✅ Enviado.", ephemeral=True)
        except discord.HTTPException: await i.response.send_message("Tiene los DMs cerrados.", ephemeral=True)

    @app_commands.command(description="Dar monedas a alguien (admin)")
    @app_commands.default_permissions(administrator=True)
    async def dar_admin(self, i: discord.Interaction, usuario: discord.Member, cantidad: int):
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT OR IGNORE INTO economy(guild_id,user_id) VALUES(?,?)", (i.guild.id, usuario.id))
            await db.execute("UPDATE economy SET coins=coins+? WHERE guild_id=? AND user_id=?", (cantidad, i.guild.id, usuario.id)); await db.commit()
        await i.response.send_message(f"✅ {cantidad} monedas para {usuario.mention}")

async def setup(bot): await bot.add_cog(More(bot))
