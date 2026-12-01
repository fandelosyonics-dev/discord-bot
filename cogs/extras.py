import json, random, re, ast, operator, asyncio, time, datetime
import discord
from utils import get_setting, set_setting, all_settings, init_settings
from discord import app_commands
from discord.ext import commands

perm = app_commands.default_permissions

# ---------- calculadora segura ----------
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg}
def _ev(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in OPS:
        a, b = _ev(n.left), _ev(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 100: raise ValueError
        return OPS[type(n.op)](a, b)
    if isinstance(n, ast.UnaryOp) and type(n.op) in OPS: return OPS[type(n.op)](_ev(n.operand))
    raise ValueError

# ---------- Tres en raya ----------
class TTTButton(discord.ui.Button):
    def __init__(self, x, y):
        super().__init__(style=discord.ButtonStyle.secondary, label="\u200b", row=y); self.x, self.y = x, y
    async def callback(self, i):
        v: "TTT" = self.view
        if i.user != v.turn: return await i.response.send_message("No es tu turno.", ephemeral=True)
        self.label = "X" if v.turn == v.p1 else "O"
        self.style = discord.ButtonStyle.danger if v.turn == v.p1 else discord.ButtonStyle.success
        self.disabled = True
        v.board[self.y][self.x] = self.label
        w = v.winner()
        if w or all(all(c for c in r) for r in v.board):
            for c in v.children: c.disabled = True
            msg = f"🏆 ¡Ganó {v.turn.mention}!" if w else "🤝 ¡Empate!"
            v.stop()
        else:
            v.turn = v.p2 if v.turn == v.p1 else v.p1
            msg = f"Turno de {v.turn.mention}"
        await i.response.edit_message(content=msg, view=v)

class TTT(discord.ui.View):
    def __init__(self, p1, p2):
        super().__init__(timeout=120)
        self.p1, self.p2, self.turn = p1, p2, p1
        self.board = [[None] * 3 for _ in range(3)]
        for y in range(3):
            for x in range(3): self.add_item(TTTButton(x, y))
    def winner(self):
        b = self.board
        lines = b + [list(c) for c in zip(*b)] + [[b[i][i] for i in range(3)], [b[i][2 - i] for i in range(3)]]
        return any(l[0] and l[0] == l[1] == l[2] for l in lines)

# ---------- Blackjack ----------
def card_val(hand):
    t = sum(min(c, 10) if c != 1 else 11 for c in hand); a = hand.count(1)
    while t > 21 and a: t -= 10; a -= 1
    return t
def show(hand): return " ".join({1: "A", 11: "J", 12: "Q", 13: "K"}.get(c, str(c)) for c in hand)

class BJ(discord.ui.View):
    def __init__(self, user):
        super().__init__(timeout=90)
        self.user = user; self.p = [random.randint(1, 13), random.randint(1, 13)]; self.d = [random.randint(1, 13), random.randint(1, 13)]
    def embed(self, end=None):
        e = discord.Embed(title="🃏 Blackjack", color=0x2ECC71)
        e.add_field(name=f"Tú ({card_val(self.p)})", value=show(self.p))
        e.add_field(name=f"Casa ({card_val(self.d) if end else '?'})", value=show(self.d) if end else show(self.d[:1]) + " ?")
        if end: e.description = end
        return e
    async def interaction_check(self, i): return i.user == self.user
    @discord.ui.button(label="Pedir", style=discord.ButtonStyle.primary)
    async def hit(self, i, b):
        self.p.append(random.randint(1, 13))
        if card_val(self.p) > 21:
            self.stop(); [setattr(c, "disabled", True) for c in self.children]
            return await i.response.edit_message(embed=self.embed("💥 Te pasaste. ¡Perdiste!"), view=self)
        await i.response.edit_message(embed=self.embed(), view=self)
    @discord.ui.button(label="Plantarme", style=discord.ButtonStyle.secondary)
    async def stand(self, i, b):
        while card_val(self.d) < 17: self.d.append(random.randint(1, 13))
        p, d = card_val(self.p), card_val(self.d)
        r = "🎉 ¡Ganaste!" if d > 21 or p > d else "🤝 Empate" if p == d else "😈 Ganó la casa"
        self.stop(); [setattr(c, "disabled", True) for c in self.children]
        await i.response.edit_message(embed=self.embed(r), view=self)

TRIVIA = [
    ("¿Capital de Australia?", ["Canberra", "Sídney", "Melbourne", "Perth"]),
    ("¿Cuál es el planeta más grande del sistema solar?", ["Júpiter", "Saturno", "Neptuno", "Tierra"]),
    ("¿Cuántos huesos tiene un adulto?", ["206", "180", "250", "300"]),
    ("¿Quién pintó La Mona Lisa?", ["Leonardo da Vinci", "Miguel Ángel", "Picasso", "Van Gogh"]),
    ("¿Cuál es el océano más grande?", ["Pacífico", "Atlántico", "Índico", "Ártico"]),
    ("¿En qué año llegó el hombre a la Luna?", ["1969", "1959", "1975", "1981"]),
    ("¿Cuál es el elemento químico del oro?", ["Au", "Ag", "Go", "Or"]),
    ("¿Cuál es el país más grande del mundo?", ["Rusia", "China", "Canadá", "EE.UU."]),
    ("¿Cuántos jugadores hay en un equipo de fútbol en cancha?", ["11", "9", "10", "12"]),
    ("¿Quién escribió Cien años de soledad?", ["Gabriel García Márquez", "Borges", "Neruda", "Cortázar"]),
]
class TriviaView(discord.ui.View):
    def __init__(self, user, correct, opts):
        super().__init__(timeout=30); self.user, self.correct = user, correct
        for o in opts:
            b = discord.ui.Button(label=o); b.callback = self.make(o, b); self.add_item(b)
    def make(self, o, b):
        async def cb(i):
            if i.user != self.user: return await i.response.send_message("No es tu trivia.", ephemeral=True)
            for c in self.children:
                c.disabled = True
                if c.label == self.correct: c.style = discord.ButtonStyle.success
            if o != self.correct: b.style = discord.ButtonStyle.danger
            self.stop()
            await i.response.edit_message(content="✅ ¡Correcto!" if o == self.correct else f"❌ Era **{self.correct}**", view=self)
        return cb

class Extras(commands.Cog):
    ajustes = app_commands.Group(name="ajustes", description="Ajustes del servidor (admin)", default_permissions=discord.Permissions(administrator=True), guild_only=True)

    async def cog_load(self):
        await init_settings()
        for g, v in await all_settings("antilink"):
            if v == "1": self.antilink.add(g)
        for g, v in await all_settings("badwords"):
            self.badwords[g] = {w for w in v.split("\n") if w}

    @ajustes.command(name="antilink", description="Activar o desactivar el bloqueo de links")
    async def a_antilink(self, i: discord.Interaction, activo: bool):
        (self.antilink.add if activo else self.antilink.discard)(i.guild.id)
        await set_setting(i.guild.id, "antilink", "1" if activo else "0")
        await i.response.send_message(f"🔗 Antilink: {'ON' if activo else 'OFF'}")

    @ajustes.command(name="palabra_add", description="Añadir palabra prohibida")
    async def a_padd(self, i: discord.Interaction, palabra: str):
        w = self.badwords.setdefault(i.guild.id, set()); w.add(palabra.lower().strip())
        await set_setting(i.guild.id, "badwords", "\n".join(sorted(w))); await i.response.send_message("✅ Añadida.", ephemeral=True)

    @ajustes.command(name="palabra_quitar", description="Quitar palabra prohibida")
    async def a_pdel(self, i: discord.Interaction, palabra: str):
        w = self.badwords.setdefault(i.guild.id, set()); w.discard(palabra.lower().strip())
        await set_setting(i.guild.id, "badwords", "\n".join(sorted(w))); await i.response.send_message("✅ Quitada.", ephemeral=True)

    @ajustes.command(name="palabras", description="Ver palabras prohibidas")
    async def a_plist(self, i: discord.Interaction):
        await i.response.send_message(", ".join(sorted(self.badwords.get(i.guild.id, ()))) or "Ninguna.", ephemeral=True)

    @ajustes.command(name="bienvenida_mensaje", description="Mensaje de bienvenida. Usa {user} {server} {count}")
    async def a_welcome(self, i: discord.Interaction, texto: str):
        await set_setting(i.guild.id, "welcome_msg", texto[:500]); await i.response.send_message("✅ Guardado. Vista previa:\n" + texto.format(user=i.user.mention, server=i.guild.name, count=i.guild.member_count))

    @ajustes.command(name="niveles_canal", description="Canal para avisos de subida de nivel (vacío = mismo canal)")
    async def a_lvl(self, i: discord.Interaction, canal: discord.TextChannel = None):
        await set_setting(i.guild.id, "level_ch", canal.id if canal else 0); await i.response.send_message("✅ Listo.")

    @ajustes.command(name="nivel_rol", description="Dar un rol al alcanzar un nivel")
    async def a_lvlrole(self, i: discord.Interaction, nivel: app_commands.Range[int, 1, 200], rol: discord.Role):
        cur = json.loads(await get_setting(i.guild.id, "level_roles", "{}")); cur[str(nivel)] = rol.id
        await set_setting(i.guild.id, "level_roles", json.dumps(cur)); await i.response.send_message(f"✅ Nivel {nivel} → {rol.mention}", allowed_mentions=discord.AllowedMentions.none())

    def __init__(self, bot):
        self.bot = bot; self.snipes = {}; self.afk = {}; self.guess = {}
        self.badwords = {}  # guild -> set
        self.antilink = set(); self.spam = {}

    # ---------- listeners ----------
    @commands.Cog.listener()
    async def on_message_delete(self, m):
        if m.guild and not m.author.bot: self.snipes[m.channel.id] = (m.author, m.content, time.time())

    @commands.Cog.listener()
    async def on_message(self, m):
        if m.author.bot or not m.guild: return
        # AFK
        if m.author.id in self.afk:
            del self.afk[m.author.id]; await m.channel.send(f"👋 Bienvenido de vuelta {m.author.mention}, quité tu AFK.", delete_after=8)
        for u in m.mentions:
            if u.id in self.afk: await m.channel.send(f"💤 {u.display_name} está AFK: {self.afk[u.id]}", delete_after=8)
        if m.author.guild_permissions.manage_messages: return
        # antilink
        if m.guild.id in self.antilink and re.search(r"https?://|discord\.gg/", m.content):
            await m.delete(); return await m.channel.send(f"🚫 {m.author.mention} no se permiten links.", delete_after=5)
        # palabras prohibidas
        if any(w in m.content.lower() for w in self.badwords.get(m.guild.id, ())):
            await m.delete(); return await m.channel.send(f"🚫 {m.author.mention} cuida tu lenguaje.", delete_after=5)
        # antispam: 6 msgs en 5s
        k = (m.guild.id, m.author.id); now = time.time()
        l = [t for t in self.spam.get(k, []) if now - t < 5] + [now]; self.spam[k] = l
        if len(l) >= 6:
            self.spam[k] = []
            try: await m.author.timeout(datetime.timedelta(minutes=5), reason="Spam")
            except discord.Forbidden: pass
            await m.channel.send(f"🔇 {m.author.mention} aislado 5 min por spam.", delete_after=8)

    # ---------- moderación extra ----------
    @app_commands.command(description="Bloquear el canal actual")
    @perm(manage_channels=True)
    async def lock(self, i: discord.Interaction):
        await i.channel.set_permissions(i.guild.default_role, send_messages=False); await i.response.send_message("🔒 Canal bloqueado.")
    @app_commands.command(description="Desbloquear el canal actual")
    @perm(manage_channels=True)
    async def unlock(self, i: discord.Interaction):
        await i.channel.set_permissions(i.guild.default_role, send_messages=None); await i.response.send_message("🔓 Canal desbloqueado.")
    @app_commands.command(description="Cambiar apodo")
    @perm(manage_nicknames=True)
    async def apodo(self, i: discord.Interaction, usuario: discord.Member, apodo: str = None):
        await usuario.edit(nick=apodo); await i.response.send_message("✅ Apodo actualizado.")
    @app_commands.command(description="Dar rol")
    @perm(manage_roles=True)
    async def rol_dar(self, i: discord.Interaction, usuario: discord.Member, rol: discord.Role):
        if rol >= i.user.top_role and i.user != i.guild.owner: return await i.response.send_message("Ese rol es muy alto.", ephemeral=True)
        await usuario.add_roles(rol); await i.response.send_message(f"✅ {rol.mention} dado a {usuario.mention}", allowed_mentions=discord.AllowedMentions.none())
    @app_commands.command(description="Quitar rol")
    @perm(manage_roles=True)
    async def rol_quitar(self, i: discord.Interaction, usuario: discord.Member, rol: discord.Role):
        if rol >= i.user.top_role and i.user != i.guild.owner: return await i.response.send_message("Ese rol es muy alto.", ephemeral=True)
        await usuario.remove_roles(rol); await i.response.send_message(f"✅ {rol.mention} quitado a {usuario.mention}", allowed_mentions=discord.AllowedMentions.none())
    @app_commands.command(description="Ver último mensaje borrado del canal")
    @perm(manage_messages=True)
    async def snipe(self, i: discord.Interaction):
        s = self.snipes.get(i.channel_id)
        if not s: return await i.response.send_message("Nada que mostrar.", ephemeral=True)
        e = discord.Embed(description=s[1] or "(sin texto)", color=0xFEE75C); e.set_author(name=str(s[0]), icon_url=s[0].display_avatar.url)
        await i.response.send_message(embed=e)
    @app_commands.command(description="Ver lista de baneados")
    @perm(ban_members=True)
    async def banlist(self, i: discord.Interaction):
        b = [f"{e.user} (`{e.user.id}`)" async for e in i.guild.bans(limit=25)]
        await i.response.send_message("\n".join(b) or "No hay baneados.", ephemeral=True)
    @app_commands.command(description="Expulsar y borrar mensajes recientes (softban)")
    @perm(ban_members=True)
    async def softban(self, i: discord.Interaction, usuario: discord.Member, razon: str = "Softban"):
        if usuario.top_role >= i.user.top_role and i.user != i.guild.owner: return await i.response.send_message("No puedes.", ephemeral=True)
        await usuario.ban(reason=razon, delete_message_days=1); await i.guild.unban(usuario); await i.response.send_message(f"🧽 {usuario} softbaneado.")

    # ---------- utilidades ----------
    @app_commands.command(description="Calculadora")
    async def calc(self, i: discord.Interaction, expresion: str):
        try: r = _ev(ast.parse(expresion.replace("^", "**"), mode="eval").body); await i.response.send_message(f"🧮 `{expresion}` = **{r}**")
        except Exception: await i.response.send_message("Expresión inválida.", ephemeral=True)
    @app_commands.command(description="Info de un rol")
    async def roleinfo(self, i: discord.Interaction, rol: discord.Role):
        e = discord.Embed(title=rol.name, color=rol.color); e.add_field(name="ID", value=rol.id); e.add_field(name="Miembros", value=len(rol.members))
        e.add_field(name="Creado", value=discord.utils.format_dt(rol.created_at, "R")); await i.response.send_message(embed=e)
    @app_commands.command(description="Estado del bot")
    async def botinfo(self, i: discord.Interaction):
        e = discord.Embed(title="🤖 Bot", color=0x5865F2); e.add_field(name="Versión", value=open("VERSION").read().strip() if __import__("os").path.exists("VERSION") else "?"); e.add_field(name="Servidores", value=len(self.bot.guilds))
        e.add_field(name="Latencia", value=f"{round(self.bot.latency*1000)} ms"); e.add_field(name="Comandos", value=len(self.bot.tree.get_commands()))
        await i.response.send_message(embed=e)
    @app_commands.command(description="Generar código QR")
    async def qr(self, i: discord.Interaction, texto: str):
        from urllib.parse import quote
        e = discord.Embed(title="QR"); e.set_image(url=f"https://api.qrserver.com/v1/create-qr-code/?size=300x300&data={quote(texto)}")
        await i.response.send_message(embed=e)
    @app_commands.command(name="afk", description="Ponerte AFK")
    async def afk_cmd(self, i: discord.Interaction, motivo: str = "AFK"):
        self.afk[i.user.id] = motivo; await i.response.send_message(f"💤 Ahora estás AFK: {motivo}")
    @app_commands.command(description="Enviar una sugerencia en este canal")
    async def sugerencia(self, i: discord.Interaction, texto: str):
        e = discord.Embed(title="💡 Sugerencia", description=texto, color=0xF1C40F); e.set_footer(text=f"Por {i.user}", icon_url=i.user.display_avatar.url)
        await i.response.send_message(embed=e); m = await i.original_response(); await m.add_reaction("👍"); await m.add_reaction("👎")
    @app_commands.command(description="El bot dice algo (admin)")
    @perm(administrator=True)
    async def decir(self, i: discord.Interaction, texto: str):
        await i.channel.send(texto, allowed_mentions=discord.AllowedMentions.none()); await i.response.send_message("✅", ephemeral=True)
    @app_commands.command(description="Cuenta regresiva a una fecha AAAA-MM-DD")
    async def cuenta(self, i: discord.Interaction, fecha: str):
        try: d = datetime.datetime.strptime(fecha, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
        except ValueError: return await i.response.send_message("Formato: 2026-12-25", ephemeral=True)
        await i.response.send_message(f"⏳ Falta {discord.utils.format_dt(d, 'R')} ({discord.utils.format_dt(d, 'D')})")
    @app_commands.command(description="Mostrar el banner/ícono del servidor")
    async def icono(self, i: discord.Interaction):
        if not i.guild.icon: return await i.response.send_message("Sin ícono.", ephemeral=True)
        e = discord.Embed(title=i.guild.name); e.set_image(url=i.guild.icon.url); await i.response.send_message(embed=e)

    # ---------- minijuegos ----------
    @app_commands.command(description="Tres en raya contra otro usuario")
    async def tictactoe(self, i: discord.Interaction, rival: discord.Member):
        if rival.bot or rival == i.user: return await i.response.send_message("Elige a otra persona.", ephemeral=True)
        await i.response.send_message(f"❌ {i.user.mention} vs ⭕ {rival.mention}\nTurno de {i.user.mention}", view=TTT(i.user, rival))
    @app_commands.command(description="Blackjack")
    async def blackjack(self, i: discord.Interaction):
        v = BJ(i.user); await i.response.send_message(embed=v.embed(), view=v)
    @app_commands.command(description="Pregunta de trivia")
    async def trivia(self, i: discord.Interaction):
        q, o = random.choice(TRIVIA); opts = o[:]; random.shuffle(opts)
        await i.response.send_message(f"❓ **{q}**", view=TriviaView(i.user, o[0], opts))
    @app_commands.command(description="Tragamonedas")
    async def slots(self, i: discord.Interaction):
        s = [random.choice("🍒🍋🍇🔔💎7️⃣") for _ in range(3)]
        r = "🎉 ¡JACKPOT!" if len(set(s)) == 1 else "😮 Casi, dos iguales" if len(set(s)) == 2 else "Perdiste"
        await i.response.send_message(f"🎰 | {' '.join(s)} |\n{r}")
    @app_commands.command(description="Adivina el número del 1 al 100")
    async def adivina(self, i: discord.Interaction, numero: app_commands.Range[int, 1, 100]):
        k = (i.guild_id, i.user.id); n, t = self.guess.setdefault(k, [random.randint(1, 100), 0]); t += 1; self.guess[k][1] = t
        if numero == n: del self.guess[k]; return await i.response.send_message(f"🎉 ¡Correcto! Era **{n}** en {t} intentos.")
        await i.response.send_message(f"{'⬆️ Más alto' if numero < n else '⬇️ Más bajo'} (intento {t})")
    @app_commands.command(description="Medidor de compatibilidad")
    async def ship(self, i: discord.Interaction, a: discord.Member, b: discord.Member):
        p = random.Random(a.id + b.id).randint(0, 100)
        await i.response.send_message(f"💘 {a.display_name} + {b.display_name} = **{p}%** {'🔥' if p > 70 else '🙂' if p > 40 else '💔'}")
    @app_commands.command(description="Abrazar a alguien")
    async def abrazo(self, i: discord.Interaction, usuario: discord.Member):
        await i.response.send_message(f"🤗 {i.user.mention} abrazó a {usuario.mention}")
    @app_commands.command(description="Medidor aleatorio de algo")
    async def porcentaje(self, i: discord.Interaction, usuario: discord.Member, cosa: str):
        await i.response.send_message(f"📊 {usuario.display_name} es {random.randint(0,100)}% {cosa}")
    @app_commands.command(description="Escribir al revés")
    async def reverso(self, i: discord.Interaction, texto: str):
        await i.response.send_message(texto[::-1], allowed_mentions=discord.AllowedMentions.none())
    @app_commands.command(description="Un chiste")
    async def chiste(self, i: discord.Interaction):
        await i.response.send_message(random.choice([
            "¿Qué le dice un jaguar a otro? Jaguar you?", "¿Por qué los pájaros vuelan al sur? Porque caminando tardarían mucho.",
            "—Doctor, me siento invisible. —¿Quién dijo eso?", "¿Cuál es el colmo de un electricista? Que su esposa se llame Luz y no lo ilumine.",
            "¿Qué hace una abeja en el gimnasio? ¡Zum-ba!"]))

async def setup(bot): await bot.add_cog(Extras(bot))
