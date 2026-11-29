import os
import io, time, asyncio
import discord
from discord import app_commands
from discord.ext import commands
import aiosqlite

DB = os.getenv("DB_PATH", "bot.db")
CATS = [("Soporte", "🛠️"), ("Reporte", "🚨"), ("Compras", "🛒"), ("Otro", "❓")]

async def init():
    async with aiosqlite.connect(DB) as db:
        await db.executescript("""
        CREATE TABLE IF NOT EXISTS tcfg(guild_id INTEGER PRIMARY KEY, staff_role INTEGER, log_ch INTEGER, category INTEGER);
        CREATE TABLE IF NOT EXISTS tickets(channel_id INTEGER PRIMARY KEY, guild_id INTEGER, owner_id INTEGER, claimed_by INTEGER, kind TEXT, created REAL);
        """); await db.commit()

async def cfg(gid):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT staff_role,log_ch,category FROM tcfg WHERE guild_id=?", (gid,)); r = await c.fetchone()
    return r or (None, None, None)

async def setcfg(gid, f, v):
    async with aiosqlite.connect(DB) as db:
        await db.execute("INSERT OR IGNORE INTO tcfg(guild_id) VALUES(?)", (gid,))
        await db.execute(f"UPDATE tcfg SET {f}=? WHERE guild_id=?", (v, gid)); await db.commit()

async def ticket_row(cid):
    async with aiosqlite.connect(DB) as db:
        c = await db.execute("SELECT owner_id,claimed_by,kind,created FROM tickets WHERE channel_id=?", (cid,)); return await c.fetchone()

async def is_staff(i):
    sr = (await cfg(i.guild.id))[0]
    return i.user.guild_permissions.manage_channels or (sr and i.user.get_role(sr))

class CategorySelect(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder="Elige el tipo de ticket…", custom_id="tk_select",
                         options=[discord.SelectOption(label=n, emoji=e, value=n) for n, e in CATS])
    async def callback(self, i: discord.Interaction):
        kind = self.values[0]
        async with aiosqlite.connect(DB) as db:
            c = await db.execute("SELECT COUNT(*) FROM tickets WHERE guild_id=? AND owner_id=?", (i.guild.id, i.user.id)); n = (await c.fetchone())[0]
        if n >= 2:
            return await i.response.send_message("Ya tienes 2 tickets abiertos.", ephemeral=True)
        sr, _, cat = await cfg(i.guild.id)
        ow = {i.guild.default_role: discord.PermissionOverwrite(view_channel=False),
              i.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, attach_files=True),
              i.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)}
        role = i.guild.get_role(sr) if sr else None
        if role: ow[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)
        category = i.guild.get_channel(cat) if cat else (i.channel.category)
        num = int(time.time()) % 100000
        ch = await i.guild.create_text_channel(f"{kind.lower()}-{i.user.name}-{num}"[:90], overwrites=ow, category=category,
                                               topic=f"Ticket de {i.user} ({kind})")
        async with aiosqlite.connect(DB) as db:
            await db.execute("INSERT INTO tickets VALUES(?,?,?,?,?,?)", (ch.id, i.guild.id, i.user.id, None, kind, time.time())); await db.commit()
        e = discord.Embed(title=f"🎫 Ticket: {kind}", description=f"Hola {i.user.mention}, cuéntanos tu caso.\nEl staff te atenderá pronto.", color=0x5865F2)
        await ch.send(content=(role.mention if role else None), embed=e, view=TicketControls())
        await i.response.send_message(f"✅ Ticket creado: {ch.mention}", ephemeral=True)

class TicketPanel(discord.ui.View):
    def __init__(self): super().__init__(timeout=None); self.add_item(CategorySelect())

class TicketControls(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="Reclamar", emoji="🙋", style=discord.ButtonStyle.success, custom_id="tk_claim")
    async def claim(self, i, b):
        if not await is_staff(i): return await i.response.send_message("Solo el staff.", ephemeral=True)
        async with aiosqlite.connect(DB) as db:
            await db.execute("UPDATE tickets SET claimed_by=? WHERE channel_id=?", (i.user.id, i.channel_id)); await db.commit()
        await i.response.send_message(f"🙋 {i.user.mention} se encargará de este ticket.")
    @discord.ui.button(label="Cerrar", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="tk_close")
    async def close(self, i, b):
        row = await ticket_row(i.channel_id)
        if not row: return await i.response.send_message("Esto no es un ticket.", ephemeral=True)
        if i.user.id != row[0] and not await is_staff(i): return await i.response.send_message("No puedes cerrarlo.", ephemeral=True)
        await i.response.send_message("🔒 Guardando transcripción y cerrando en 5 s…")
        await close_ticket(i.channel, i.user, row)

async def close_ticket(ch, closer, row):
    lines = []
    async for m in ch.history(limit=None, oldest_first=True):
        lines.append(f"[{m.created_at:%Y-%m-%d %H:%M}] {m.author}: {m.content}" + "".join(f" [{a.url}]" for a in m.attachments))
    data = "\n".join(lines).encode()
    _, logch, _ = await cfg(ch.guild.id)
    owner = ch.guild.get_member(row[0])
    if logch and (lc := ch.guild.get_channel(logch)):
        e = discord.Embed(title="📁 Ticket cerrado", color=0xED4245)
        e.add_field(name="Canal", value=ch.name); e.add_field(name="Dueño", value=f"<@{row[0]}>")
        e.add_field(name="Cerrado por", value=closer.mention); e.add_field(name="Tipo", value=row[2])
        await lc.send(embed=e, file=discord.File(io.BytesIO(data), f"{ch.name}.txt"))
    if owner:
        try: await owner.send(f"Tu ticket en **{ch.guild.name}** fue cerrado. Transcripción:", file=discord.File(io.BytesIO(data), f"{ch.name}.txt"))
        except discord.HTTPException: pass
    async with aiosqlite.connect(DB) as db:
        await db.execute("DELETE FROM tickets WHERE channel_id=?", (ch.id,)); await db.commit()
    await asyncio.sleep(5); await ch.delete()

class Tickets(commands.Cog):
    def __init__(self, bot): self.bot = bot
    async def cog_load(self):
        await init(); self.bot.add_view(TicketPanel()); self.bot.add_view(TicketControls())

    @app_commands.command(description="Crear el panel de tickets en este canal")
    @app_commands.default_permissions(administrator=True)
    async def ticket_panel(self, i: discord.Interaction):
        e = discord.Embed(title="🎫 Centro de soporte", description="Elige una categoría en el menú para abrir un ticket privado con el staff.", color=0x5865F2)
        await i.channel.send(embed=e, view=TicketPanel()); await i.response.send_message("Panel creado.", ephemeral=True)

    @app_commands.command(description="Definir el rol de staff de tickets")
    @app_commands.default_permissions(administrator=True)
    async def ticket_staff(self, i: discord.Interaction, rol: discord.Role):
        await setcfg(i.guild.id, "staff_role", rol.id); await i.response.send_message(f"✅ Staff: {rol.mention}", allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(description="Canal donde se guardan transcripciones")
    @app_commands.default_permissions(administrator=True)
    async def ticket_logs(self, i: discord.Interaction, canal: discord.TextChannel):
        await setcfg(i.guild.id, "log_ch", canal.id); await i.response.send_message(f"✅ Transcripciones en {canal.mention}")

    @app_commands.command(description="Categoría donde se crean los tickets")
    @app_commands.default_permissions(administrator=True)
    async def ticket_categoria(self, i: discord.Interaction, categoria: discord.CategoryChannel):
        await setcfg(i.guild.id, "category", categoria.id); await i.response.send_message(f"✅ Tickets en {categoria.name}")

    @app_commands.command(description="Añadir a un usuario al ticket")
    async def ticket_add(self, i: discord.Interaction, usuario: discord.Member):
        if not await ticket_row(i.channel_id): return await i.response.send_message("No es un ticket.", ephemeral=True)
        if not await is_staff(i): return await i.response.send_message("Solo staff.", ephemeral=True)
        await i.channel.set_permissions(usuario, view_channel=True, send_messages=True); await i.response.send_message(f"➕ {usuario.mention} añadido.")

    @app_commands.command(description="Quitar a un usuario del ticket")
    async def ticket_remove(self, i: discord.Interaction, usuario: discord.Member):
        if not await ticket_row(i.channel_id): return await i.response.send_message("No es un ticket.", ephemeral=True)
        if not await is_staff(i): return await i.response.send_message("Solo staff.", ephemeral=True)
        await i.channel.set_permissions(usuario, overwrite=None); await i.response.send_message(f"➖ {usuario.mention} quitado.")

    @app_commands.command(description="Renombrar el ticket")
    async def ticket_renombrar(self, i: discord.Interaction, nombre: str):
        if not await ticket_row(i.channel_id): return await i.response.send_message("No es un ticket.", ephemeral=True)
        if not await is_staff(i): return await i.response.send_message("Solo staff.", ephemeral=True)
        await i.response.send_message("✏️ Hecho."); await i.channel.edit(name=nombre[:90])

async def setup(bot): await bot.add_cog(Tickets(bot))
