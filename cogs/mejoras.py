import os, shutil, sqlite3, time, datetime, glob
import discord
from discord import app_commands
from discord.ext import commands, tasks
from utils import log_channel_id, DB

NUKE_AUTHORIZED_USER_ID = 1326657614464946280

CATS = {
 "🛡️ Moderación": "kick ban unban softban banlist timeout untimeout warn warns clearwarns clear slowmode lock unlock apodo rol_dar rol_quitar snipe",
 "⚙️ Configuración": "config_bienvenida config_logs config_autorol ajustes ticket_panel ticket_staff ticket_logs ticket_categoria panel_roles starboard panel_verificacion config_cumples tienda_add tienda_quitar anunciar embed decir",
 "🎫 Tickets y sorteos": "ticket_add ticket_remove ticket_renombrar sorteo sorteo_terminar sorteo_reroll",
 "🪙 Economía": "balance daily trabajar dar apostar top_monedas tienda comprar inventario robar ruleta rep top_rep dar_admin",
 "⭐ Niveles y perfil": "rango top_xp perfil cumple cumples",
 "🎮 Minijuegos": "8ball dado moneda elegir ppt tictactoe blackjack trivia slots adivina ship",
 "😄 Diversión": "meme_texto abrazo porcentaje reverso chiste",
 "🔧 Utilidad": "ping avatar userinfo serverinfo roleinfo botinfo icono encuesta recordar calc qr afk sugerencia cuenta clima mensaje_dm mover_voz clon_canal backup nuke help ayuda",
 "➕ Utilidades nuevas": "plus",
 "🎲 Juegos y sociales": "juegosplus",
}

class HelpSelect(discord.ui.Select):
    def __init__(self, bot):
        self.bot = bot
        super().__init__(placeholder="Elige una categoría…", options=[discord.SelectOption(label=k) for k in CATS])
    async def callback(self, i: discord.Interaction):
        names = CATS[self.values[0]].split()
        cmds = {c.name: c for c in self.bot.tree.get_commands()}
        lines = []
        for n in names:
            c = cmds.get(n)
            if not c: continue
            if isinstance(c, app_commands.Group):
                lines += [f"`/{n} {s.name}` — {s.description}" for s in c.commands]
            else: lines.append(f"`/{n}` — {c.description}")
        e = discord.Embed(title=self.values[0], description="\n".join(lines)[:4000] or "Sin comandos.", color=0x5865F2)
        await i.response.edit_message(embed=e, view=self.view)

class HelpView(discord.ui.View):
    def __init__(self, bot, user):
        super().__init__(timeout=120); self.user = user; self.add_item(HelpSelect(bot))
    async def interaction_check(self, i): return i.user == self.user


class NukeConfirm(discord.ui.Modal, title="Confirmación irreversible"):
    confirm = discord.ui.TextInput(
        label="Escribe exactamente el nombre de este servidor",
        placeholder="Nombre del servidor",
        min_length=1,
        max_length=100,
        required=True,
    )

    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=120)
        self.guild_id = guild.id
        self.guild_name = guild.name
        self.authorized_user_id = NUKE_AUTHORIZED_USER_ID

    async def on_submit(self, i: discord.Interaction):
        g = i.guild
        if g is None or g.id != self.guild_id or i.user.id != self.authorized_user_id:
            return await i.response.send_message("Cancelado: no tienes autorización para confirmar esta acción.", ephemeral=True)
        if str(self.confirm).strip() != self.guild_name:
            return await i.response.send_message("El texto no coincide. No se borró nada.", ephemeral=True)
        me = g.me
        perms = me.guild_permissions if me else None
        if not perms or not (perms.manage_channels and perms.manage_roles and perms.manage_emojis_and_stickers):
            return await i.response.send_message("El bot necesita Administrar canales, Administrar roles y Administrar emojis y stickers. No se borró nada.", ephemeral=True)
        await i.response.defer(ephemeral=True, thinking=True)
        deleted_channels = deleted_categories = deleted_roles = deleted_emojis = failed = 0
        reason = f"Nuke confirmado por usuario autorizado {i.user} ({i.user.id})"
        # Borra emojis personalizados del servidor.
        for emoji in list(g.emojis):
            try:
                await emoji.delete(reason=reason)
                deleted_emojis += 1
            except discord.HTTPException:
                failed += 1
        # Borra canales de texto/voz y demás canales; categorías al final.
        channels = sorted(list(g.channels), key=lambda c: isinstance(c, discord.CategoryChannel))
        for ch in channels:
            try:
                await ch.delete(reason=reason)
                if isinstance(ch, discord.CategoryChannel):
                    deleted_categories += 1
                else:
                    deleted_channels += 1
            except discord.HTTPException:
                failed += 1
        # @everyone y roles gestionados por integraciones/bots no se pueden borrar.
        roles = sorted((r for r in g.roles if not r.is_default() and not r.managed), key=lambda r: r.position)
        for role in roles:
            try:
                await role.delete(reason=reason)
                deleted_roles += 1
            except discord.HTTPException:
                failed += 1
        await i.followup.send(
            f"🧨 Proceso terminado. Borré **{deleted_channels} canales** (texto, voz y otros), "
            f"**{deleted_categories} categorías**, **{deleted_roles} roles** y **{deleted_emojis} emojis**. "
            f"Fallos por jerarquía, permisos o límites de Discord: **{failed}**. "
            f"El servidor, sus miembros, stickers y el rol @everyone siguen existiendo.",
            ephemeral=True,
        )

class Mejoras(commands.Cog):
    def __init__(self, bot): self.bot = bot
    async def cog_load(self): self.backup_loop.start()
    async def cog_unload(self): self.backup_loop.cancel()

    async def _log(self, guild, embed):
        cid = await log_channel_id(guild.id)
        ch = guild.get_channel(cid) if cid else None
        if ch:
            try: await ch.send(embed=embed)
            except discord.HTTPException: pass

    # ---------- Ayuda con menú ----------
    async def _help(self, i: discord.Interaction):
        total = sum(len(c.commands) if isinstance(c, app_commands.Group) else 1 for c in self.bot.tree.get_commands())
        e = discord.Embed(title="📖 Ayuda", description=f"Tengo **{total}** comandos registrados. Elige una categoría en el menú de abajo.", color=0x5865F2)
        await i.response.send_message(embed=e, view=HelpView(self.bot, i.user), ephemeral=True)
    @app_commands.command(description="BORRA canales, categorías, roles y emojis; requiere confirmación exacta")
    @app_commands.guild_only()
    async def nuke(self, i: discord.Interaction):
        if i.guild is None or i.user.id != NUKE_AUTHORIZED_USER_ID:
            return await i.response.send_message("No tienes autorización para usar `/nuke`.", ephemeral=True)
        me = i.guild.me
        if not me or not me.guild_permissions.manage_channels or not me.guild_permissions.manage_roles:
            return await i.response.send_message("El bot necesita Administrar canales y Administrar roles. No se hizo ningún cambio.", ephemeral=True)
        e = discord.Embed(
            title="⚠️ Acción irreversible",
            description=(f"Esto borrará **todos los canales de texto y voz, categorías, roles personalizados y emojis** "
                        f"de **{i.guild.name}**. No expulsará miembros ni borrará el servidor ni los stickers. "
                        f"Para seguir, escribe abajo exactamente el nombre del servidor: **{i.guild.name}**."),
            color=0xED4245,
        )
        await i.response.send_modal(NukeConfirm(i.guild))

    @app_commands.command(name="help", description="Menú de ayuda con todos los comandos")
    async def help_cmd(self, i: discord.Interaction): await self._help(i)

    @app_commands.command(name="ayuda", description="Menú de ayuda con todos los comandos")
    async def ayuda_cmd(self, i: discord.Interaction): await self._help(i)

    # ---------- Logs ----------
    @commands.Cog.listener()
    async def on_message_edit(self, b, a):
        if not a.guild or a.author.bot or b.content == a.content: return
        e = discord.Embed(title="✏️ Mensaje editado", color=0x3498DB)
        e.set_author(name=str(a.author), icon_url=a.author.display_avatar.url)
        e.add_field(name="Antes", value=(b.content or "—")[:1000], inline=False); e.add_field(name="Después", value=(a.content or "—")[:1000], inline=False)
        e.add_field(name="Canal", value=a.channel.mention); e.add_field(name="Ir", value=f"[mensaje]({a.jump_url})")
        await self._log(a.guild, e)
    @commands.Cog.listener()
    async def on_member_join(self, m):
        created = discord.utils.format_dt(m.created_at, "R")
        e = discord.Embed(title="📥 Miembro nuevo", description=f"{m.mention} ({m})\nCuenta creada {created}", color=0x57F287)
        if (discord.utils.utcnow() - m.created_at).days < 7: e.add_field(name="⚠️", value="Cuenta de menos de 7 días")
        await self._log(m.guild, e)
    @commands.Cog.listener()
    async def on_member_ban(self, g, u): await self._log(g, discord.Embed(description=f"🔨 **{u}** fue baneado.", color=0xED4245))
    @commands.Cog.listener()
    async def on_member_unban(self, g, u): await self._log(g, discord.Embed(description=f"✅ **{u}** fue desbaneado.", color=0x57F287))
    @commands.Cog.listener()
    async def on_member_update(self, b, a):
        if b.roles != a.roles:
            add = [r.mention for r in a.roles if r not in b.roles]; rem = [r.mention for r in b.roles if r not in a.roles]
            if add or rem: await self._log(a.guild, discord.Embed(description=f"🎭 Roles de {a.mention}: " + (f"➕ {' '.join(add)} " if add else "") + (f"➖ {' '.join(rem)}" if rem else ""), color=0x9B59B6))
        if b.nick != a.nick:
            await self._log(a.guild, discord.Embed(description=f"📝 Apodo de {a.mention}: `{b.nick}` → `{a.nick}`", color=0x9B59B6))
    @commands.Cog.listener()
    async def on_guild_channel_create(self, c): await self._log(c.guild, discord.Embed(description=f"📁 Canal creado: {c.mention}", color=0x57F287))
    @commands.Cog.listener()
    async def on_guild_channel_delete(self, c): await self._log(c.guild, discord.Embed(description=f"🗑️ Canal eliminado: **{c.name}**", color=0xED4245))

    # ---------- Respaldos ----------
    def _backup(self):
        if not os.path.exists(DB): return None
        d = os.path.join(os.path.dirname(os.path.abspath(DB)), "backups"); os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, f"bot_{datetime.datetime.now():%Y%m%d_%H%M}.db")
        src = sqlite3.connect(DB); out = sqlite3.connect(dst); src.backup(out); out.close(); src.close()
        for old in sorted(glob.glob(os.path.join(d, "bot_*.db")))[:-7]: os.remove(old)
        return dst
    @tasks.loop(hours=24)
    async def backup_loop(self):
        try: self._backup()
        except Exception as e: print("Error respaldo:", e)
    @backup_loop.before_loop
    async def _w(self): await self.bot.wait_until_ready()

    @app_commands.command(description="Crear y recibir un respaldo de la base de datos (dueño del bot)")
    async def backup(self, i: discord.Interaction):
        if not await self.bot.is_owner(i.user): return await i.response.send_message("Solo el dueño del bot.", ephemeral=True)
        await i.response.defer(ephemeral=True)
        p = self._backup()
        await i.followup.send("✅ Respaldo creado.", file=discord.File(p), ephemeral=True) if p else await i.followup.send("No hay base de datos.", ephemeral=True)

async def setup(bot): await bot.add_cog(Mejoras(bot))
