import random
import re
import datetime
import secrets
import string
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord import app_commands
from discord.ext import commands

# 25 helper / utility subcommands + 25 games / community subcommands.
# Keeping them under two groups avoids exceeding Discord's top-level command cap.


def _safe_text(text: str, limit: int = 1800) -> str:
    text = discord.utils.escape_mentions(text)
    return text[:limit]


def _parse_csv(text: str):
    return [x.strip() for x in text.split(",") if x.strip()]


MORSE = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.",
    "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.",
    "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.", "S": "...", "T": "-", "U": "..-",
    "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..", "0": "-----",
    "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....",
    "7": "--...", "8": "---..", "9": "----.",
}


class TriviaView(discord.ui.View):
    def __init__(self, owner_id: int, question: str, options: list[str], answer: str):
        super().__init__(timeout=45)
        self.owner_id = owner_id
        self.answer = answer
        for option in options:
            button = discord.ui.Button(label=option, style=discord.ButtonStyle.secondary)
            button.callback = self._make_callback(option)
            self.add_item(button)

    def _make_callback(self, choice: str):
        async def callback(interaction: discord.Interaction):
            if interaction.user.id != self.owner_id:
                return await interaction.response.send_message("Esta trivia la inició otra persona.", ephemeral=True)
            for item in self.children:
                item.disabled = True
                if item.label == self.answer:
                    item.style = discord.ButtonStyle.success
            if choice != self.answer:
                for item in self.children:
                    if item.label == choice:
                        item.style = discord.ButtonStyle.danger
            await interaction.response.edit_message(
                content="✅ ¡Correcto!" if choice == self.answer else f"❌ La respuesta era **{self.answer}**.",
                view=self,
            )
            self.stop()
        return callback


TRIVIA_BANK = [
    ("¿Cuál es el planeta más cercano al Sol?", ["Mercurio", "Venus", "Marte", "Júpiter"], "Mercurio"),
    ("¿Cuántos lados tiene un hexágono?", ["5", "6", "7", "8"], "6"),
    ("¿Cuál es el océano más grande?", ["Atlántico", "Índico", "Pacífico", "Ártico"], "Pacífico"),
    ("¿Qué gas absorben principalmente las plantas?", ["Oxígeno", "Nitrógeno", "Dióxido de carbono", "Helio"], "Dióxido de carbono"),
    ("¿Cuál es la capital de Japón?", ["Kioto", "Tokio", "Osaka", "Nagoya"], "Tokio"),
    ("¿Cuántos minutos tiene una hora?", ["50", "60", "70", "100"], "60"),
    ("¿Qué animal es el mamífero más grande?", ["Elefante africano", "Ballena azul", "Jirafa", "Orca"], "Ballena azul"),
    ("¿Cuál es el símbolo químico del hierro?", ["Ir", "Fe", "Hi", "H"], "Fe"),
    ("¿Cuántos colores tiene el arcoíris tradicionalmente?", ["5", "6", "7", "8"], "7"),
    ("¿En qué continente está Egipto?", ["Asia", "África", "Europa", "Oceanía"], "África"),
]


class Pack50(commands.Cog):
    plus = app_commands.Group(name="plus", description="25 utilidades nuevas")
    juegosplus = app_commands.Group(name="juegosplus", description="25 juegos y comandos sociales nuevos")

    # ── /plus: 25 utilidades ─────────────────────────────────────────────
    @plus.command(name="fecha", description="Ver fecha y hora UTC")
    async def fecha(self, i: discord.Interaction):
        now = discord.utils.utcnow()
        await i.response.send_message(f"🗓️ {discord.utils.format_dt(now, 'F')} · {discord.utils.format_dt(now, 'R')}")

    @plus.command(name="hora", description="Ver hora de una zona horaria IANA")
    async def hora(self, i: discord.Interaction, zona: str):
        try:
            now = datetime.datetime.now(ZoneInfo(zona))
        except (ZoneInfoNotFoundError, ValueError):
            return await i.response.send_message("Zona no válida. Ejemplo: `America/Ciudad_Juarez`.", ephemeral=True)
        await i.response.send_message(f"🕒 **{zona}**: {now:%Y-%m-%d %H:%M:%S %Z}")

    @plus.command(name="avatar", description="Ver el avatar de un miembro")
    async def avatar_plus(self, i: discord.Interaction, miembro: discord.Member = None):
        user = miembro or i.user
        e = discord.Embed(title=f"Avatar de {user.display_name}", color=user.color)
        e.set_image(url=user.display_avatar.with_size(1024).url)
        await i.response.send_message(embed=e)

    @plus.command(name="banner", description="Ver el banner público de una cuenta")
    async def banner(self, i: discord.Interaction, miembro: discord.Member = None):
        user = miembro or i.user
        try:
            full = await i.client.fetch_user(user.id)
        except discord.HTTPException:
            return await i.response.send_message("No pude cargar ese perfil.", ephemeral=True)
        if not full.banner:
            return await i.response.send_message("Ese usuario no tiene un banner público.", ephemeral=True)
        e = discord.Embed(title=f"Banner de {full}")
        e.set_image(url=full.banner.with_size(1024).url)
        await i.response.send_message(embed=e)

    @plus.command(name="id_usuario", description="Ver el ID de un miembro")
    async def id_usuario(self, i: discord.Interaction, miembro: discord.Member = None):
        u = miembro or i.user
        await i.response.send_message(f"🆔 {u.mention}: `{u.id}`")

    @plus.command(name="resumen_servidor", description="Resumen rápido del servidor")
    async def resumen_servidor(self, i: discord.Interaction):
        g = i.guild
        e = discord.Embed(title=f"📊 {g.name}", color=0x5865F2)
        e.add_field(name="Miembros", value=g.member_count or "—")
        e.add_field(name="Canales", value=len(g.channels))
        e.add_field(name="Roles", value=len(g.roles))
        e.add_field(name="Emojis", value=len(g.emojis))
        e.add_field(name="Boosts", value=g.premium_subscription_count or 0)
        e.add_field(name="Creado", value=discord.utils.format_dt(g.created_at, "D"), inline=False)
        await i.response.send_message(embed=e)

    @plus.command(name="miembros", description="Contar miembros, bots y humanos")
    async def miembros(self, i: discord.Interaction):
        g = i.guild
        humans = sum(not m.bot for m in g.members)
        bots = sum(m.bot for m in g.members)
        await i.response.send_message(f"👥 Total: **{g.member_count}** · Personas cargadas: **{humans}** · Bots: **{bots}**")

    @plus.command(name="boosters", description="Ver quién apoya el servidor con boosts")
    async def boosters(self, i: discord.Interaction):
        users = [m.mention for m in i.guild.members if m.premium_since]
        await i.response.send_message("🚀 Boosters: " + (", ".join(users[:50]) or "Todavía no hay boosters."))

    @plus.command(name="lista_roles", description="Mostrar roles del servidor")
    async def lista_roles(self, i: discord.Interaction):
        roles = [r.mention for r in reversed(i.guild.roles) if not r.is_default()]
        await i.response.send_message("🎭 Roles:\n" + (_safe_text(" · ".join(roles), 1900) or "No hay roles personalizados."))

    @plus.command(name="lista_canales", description="Mostrar canales de texto y voz")
    async def lista_canales(self, i: discord.Interaction):
        text = [c.mention for c in i.guild.text_channels]
        voice = [f"🔊 {c.name}" for c in i.guild.voice_channels]
        desc = "**Texto**\n" + (" · ".join(text) or "Ninguno") + "\n**Voz**\n" + (" · ".join(voice) or "Ninguno")
        await i.response.send_message(_safe_text(desc, 1900))

    @plus.command(name="info_canal", description="Ver datos del canal actual")
    async def info_canal(self, i: discord.Interaction):
        c = i.channel
        e = discord.Embed(title=f"ℹ️ {c.name}", color=0x3498DB)
        e.add_field(name="ID", value=c.id)
        e.add_field(name="Tipo", value=str(c.type))
        e.add_field(name="Creado", value=discord.utils.format_dt(c.created_at, "R"))
        if getattr(c, "category", None): e.add_field(name="Categoría", value=c.category.name)
        if getattr(c, "topic", None): e.add_field(name="Tema", value=c.topic[:1000], inline=False)
        await i.response.send_message(embed=e)

    @plus.command(name="info_rol", description="Ver información de un rol")
    async def info_rol(self, i: discord.Interaction, rol: discord.Role):
        e = discord.Embed(title=f"🎭 {rol.name}", color=rol.color)
        e.add_field(name="ID", value=rol.id)
        e.add_field(name="Miembros", value=len(rol.members))
        e.add_field(name="Mencionable", value="Sí" if rol.mentionable else "No")
        e.add_field(name="Creado", value=discord.utils.format_dt(rol.created_at, "R"))
        await i.response.send_message(embed=e)

    @plus.command(name="contar", description="Contar caracteres y palabras de un texto")
    async def contar(self, i: discord.Interaction, texto: str):
        await i.response.send_message(f"🔠 Caracteres: **{len(texto)}** · Palabras: **{len(texto.split())}** · Líneas: **{len(texto.splitlines()) or 1}**")

    @plus.command(name="vocales", description="Contar vocales y consonantes")
    async def vocales(self, i: discord.Interaction, texto: str):
        letters = [c.lower() for c in texto if c.isalpha()]
        v = sum(c in "aeiouáéíóúü" for c in letters)
        await i.response.send_message(f"🔡 Vocales: **{v}** · Consonantes: **{len(letters)-v}**")

    @plus.command(name="invertir", description="Invertir un texto")
    async def invertir(self, i: discord.Interaction, texto: str):
        await i.response.send_message(_safe_text(texto[::-1]))

    @plus.command(name="mayusculas", description="Convertir un texto a mayúsculas")
    async def mayusculas(self, i: discord.Interaction, texto: str):
        await i.response.send_message(_safe_text(texto.upper()))

    @plus.command(name="minusculas", description="Convertir un texto a minúsculas")
    async def minusculas(self, i: discord.Interaction, texto: str):
        await i.response.send_message(_safe_text(texto.lower()))

    @plus.command(name="titulo", description="Poner cada palabra en formato título")
    async def titulo(self, i: discord.Interaction, texto: str):
        await i.response.send_message(_safe_text(texto.title()))

    @plus.command(name="limpiar_espacios", description="Quitar espacios repetidos y saltos sobrantes")
    async def limpiar_espacios(self, i: discord.Interaction, texto: str):
        await i.response.send_message(_safe_text(" ".join(texto.split())))

    @plus.command(name="morse", description="Codificar texto en código Morse")
    async def morse(self, i: discord.Interaction, texto: str):
        result = " / ".join(" ".join(MORSE.get(c, "?") for c in word.upper()) for word in texto.split())
        await i.response.send_message(_safe_text(result or "—"))

    @plus.command(name="binario", description="Convertir texto a bytes binarios UTF-8")
    async def binario(self, i: discord.Interaction, texto: str):
        result = " ".join(f"{b:08b}" for b in texto.encode("utf-8"))
        if len(result) > 1800: return await i.response.send_message("El texto es demasiado largo para convertirlo aquí.", ephemeral=True)
        await i.response.send_message(f"`{result}`")

    @plus.command(name="porcentaje", description="Calcular qué porcentaje representa A de B")
    async def porcentaje_plus(self, i: discord.Interaction, parte: app_commands.Range[float, -1e12, 1e12], total: app_commands.Range[float, -1e12, 1e12]):
        if total == 0: return await i.response.send_message("El total no puede ser cero.", ephemeral=True)
        await i.response.send_message(f"🧮 **{parte:g}** representa **{parte/total*100:.2f}%** de **{total:g}**.")

    @plus.command(name="regla_tres", description="Resolver una regla de tres simple: A/B = C/X")
    async def regla_tres(self, i: discord.Interaction, a: app_commands.Range[float, -1e12, 1e12], b: app_commands.Range[float, -1e12, 1e12], c: app_commands.Range[float, -1e12, 1e12]):
        if a == 0: return await i.response.send_message("A no puede ser cero.", ephemeral=True)
        await i.response.send_message(f"🧮 X = (B × C) / A = **{b*c/a:g}**")

    @plus.command(name="aleatorio", description="Elegir un número entre mínimo y máximo")
    async def aleatorio(self, i: discord.Interaction, minimo: int, maximo: int):
        if minimo > maximo: return await i.response.send_message("El mínimo no puede superar al máximo.", ephemeral=True)
        if maximo - minimo > 10**12: return await i.response.send_message("Ese intervalo es demasiado grande.", ephemeral=True)
        await i.response.send_message(f"🎲 Salió **{random.randint(minimo, maximo)}**")

    @plus.command(name="elegir", description="Elegir al azar entre opciones separadas por coma")
    async def elegir_plus(self, i: discord.Interaction, opciones: str):
        choices = _parse_csv(opciones)
        if len(choices) < 2: return await i.response.send_message("Pon al menos dos opciones separadas por comas.", ephemeral=True)
        await i.response.send_message(f"🎯 Elijo: **{_safe_text(random.choice(choices), 200)}**")

    # ── /juegosplus: 25 juegos y social ──────────────────────────────────
    @juegosplus.command(name="dados", description="Lanzar varios dados con la cantidad y caras que elijas")
    async def dados(self, i: discord.Interaction, cantidad: app_commands.Range[int, 1, 10] = 2, caras: app_commands.Range[int, 2, 100] = 6):
        values = [random.randint(1, caras) for _ in range(cantidad)]
        await i.response.send_message(f"🎲 {values} · Total: **{sum(values)}**")

    @juegosplus.command(name="moneda", description="Lanzar una moneda")
    async def moneda(self, i: discord.Interaction):
        await i.response.send_message(f"🪙 **{random.choice(['Cara', 'Cruz'])}**")

    @juegosplus.command(name="adivina_cara", description="Adivinar cara o cruz")
    @app_commands.choices(apuesta=[app_commands.Choice(name="Cara", value="Cara"), app_commands.Choice(name="Cruz", value="Cruz")])
    async def adivina_cara(self, i: discord.Interaction, apuesta: app_commands.Choice[str]):
        actual = random.choice(["Cara", "Cruz"])
        await i.response.send_message(f"🪙 Salió **{actual}**. " + ("¡Le atinaste! 🎉" if apuesta.value == actual else "Esta vez no."))

    @juegosplus.command(name="bola_magica", description="Pregúntale algo a la bola mágica")
    async def bola_magica(self, i: discord.Interaction, pregunta: str):
        await i.response.send_message(f"🎱 **{_safe_text(pregunta, 250)}**\n{random.choice(['Sí, sin duda.', 'Todo apunta a que sí.', 'Es probable.', 'No cuentes con ello.', 'Mejor pregunta más tarde.', 'Las señales no son buenas.', 'Definitivamente no.', 'Puede ser.'])}")

    @juegosplus.command(name="piedra_papel_tijera", description="Jugar piedra, papel o tijera contra el bot")
    @app_commands.choices(jugada=[app_commands.Choice(name=x, value=x) for x in ("piedra", "papel", "tijera")])
    async def ppt(self, i: discord.Interaction, jugada: app_commands.Choice[str]):
        bot_choice = random.choice(("piedra", "papel", "tijera")); player = jugada.value
        win = {"piedra": "tijera", "papel": "piedra", "tijera": "papel"}
        result = "Empate 🤝" if player == bot_choice else "¡Ganaste! 🎉" if win[player] == bot_choice else "Ganó el bot 😄"
        await i.response.send_message(f"Tú: **{player}** · Bot: **{bot_choice}**\n{result}")

    @juegosplus.command(name="ruleta", description="Girar una ruleta de colores")
    async def ruleta(self, i: discord.Interaction):
        color = random.choice(["🔴 rojo", "⚫ negro", "🟢 verde", "🔵 azul", "🟡 amarillo"])
        await i.response.send_message(f"🎡 La ruleta cayó en **{color}**")

    @juegosplus.command(name="loteria", description="Generar una combinación de lotería")
    async def loteria(self, i: discord.Interaction):
        nums = sorted(random.sample(range(1, 57), 6)); extra = random.randint(1, 56)
        await i.response.send_message(f"🍀 Tus números: **{' · '.join(map(str, nums))}** | adicional: **{extra}**. Solo por diversión.")

    @juegosplus.command(name="compatibilidad", description="Porcentaje aleatorio de compatibilidad amistosa")
    async def compatibilidad(self, i: discord.Interaction, persona_a: discord.Member, persona_b: discord.Member):
        pct = random.Random(persona_a.id ^ persona_b.id).randint(0, 100)
        await i.response.send_message(f"🤝 Compatibilidad amistosa de **{persona_a.display_name}** y **{persona_b.display_name}**: **{pct}%**")

    @juegosplus.command(name="cumplido", description="Dar un cumplido amable a alguien")
    async def cumplido(self, i: discord.Interaction, miembro: discord.Member = None):
        u = miembro or i.user
        line = random.choice(["tienes una energía genial", "siempre aportas algo bueno", "tu creatividad destaca", "haces más agradable el servidor", "tienes un gran sentido del humor"])
        await i.response.send_message(f"✨ {u.mention}, {line}.")

    @juegosplus.command(name="chiste", description="Contar un chiste corto")
    async def chiste(self, i: discord.Interaction):
        jokes = ["¿Qué hace una abeja en el gimnasio? ¡Zum-ba!", "¿Qué le dice un techo a otro? Techo de menos.", "¿Por qué el libro de matemáticas estaba triste? Tenía muchos problemas.", "¿Qué hace una computadora cuando tiene frío? Cierra Windows.", "¿Cuál es el café más peligroso? El ex-preso."]
        await i.response.send_message(random.choice(jokes))

    @juegosplus.command(name="verdad", description="Sacar una pregunta de verdad tranquila")
    async def verdad(self, i: discord.Interaction):
        questions = ["¿Qué canción nunca te cansas de escuchar?", "¿Cuál fue tu mejor sorpresa este año?", "¿Qué habilidad te gustaría aprender?", "¿Qué comida podrías comer toda la semana?", "¿Qué personaje ficticio te cae mejor?", "¿Qué pequeño detalle te mejora el día?"]
        await i.response.send_message(f"💬 Verdad: {random.choice(questions)}")

    @juegosplus.command(name="reto", description="Sacar un reto amistoso y seguro")
    async def reto(self, i: discord.Interaction):
        tasks_ = ["manda un cumplido sincero a alguien", "comparte una canción que te guste", "escribe una frase sin usar la letra A", "describe tu día usando tres emojis", "cuenta un dato curioso", "di algo por lo que estés agradecido hoy"]
        await i.response.send_message(f"🎯 Reto amistoso: **{random.choice(tasks_)}**.")

    @juegosplus.command(name="abrazo", description="Mandar un abrazo virtual")
    async def abrazo(self, i: discord.Interaction, miembro: discord.Member):
        await i.response.send_message(f"🤗 {i.user.mention} le manda un abrazo a {miembro.mention}.")

    @juegosplus.command(name="chocar_manos", description="Chocar los cinco virtualmente")
    async def chocar_manos(self, i: discord.Interaction, miembro: discord.Member):
        await i.response.send_message(f"🙌 {i.user.mention} y {miembro.mention}: ¡chócala!")

    @juegosplus.command(name="duelo_dados", description="Resolver un duelo de dados entre dos miembros")
    async def duelo_dados(self, i: discord.Interaction, miembro_a: discord.Member, miembro_b: discord.Member):
        if miembro_a.bot or miembro_b.bot: return await i.response.send_message("Elige miembros humanos.", ephemeral=True)
        a, b = random.randint(1, 100), random.randint(1, 100)
        win = "Empate" if a == b else miembro_a.mention if a > b else miembro_b.mention
        await i.response.send_message(f"⚔️ {miembro_a.mention}: **{a}** · {miembro_b.mention}: **{b}**\n🏆 Resultado: {win}")

    @juegosplus.command(name="carrera", description="Carrera de emojis entre dos participantes")
    async def carrera(self, i: discord.Interaction, participante_a: str, participante_b: str):
        a, b = random.randint(1, 6), random.randint(1, 6)
        winner = "empate" if a == b else participante_a if a > b else participante_b
        await i.response.send_message(f"🏁 {participante_a}: {'🟩'*a}{'▫️'*(6-a)}\n🏁 {participante_b}: {'🟦'*b}{'▫️'*(6-b)}\nGanador: **{_safe_text(winner, 50)}**")

    @juegosplus.command(name="trivia", description="Responder una pregunta de trivia con botones")
    async def trivia(self, i: discord.Interaction):
        q, opts, answer = random.choice(TRIVIA_BANK)
        shuffled = opts[:]; random.shuffle(shuffled)
        await i.response.send_message(f"🧠 **{q}**", view=TriviaView(i.user.id, q, shuffled, answer))

    @juegosplus.command(name="anagrama", description="Resolver un anagrama sencillo (respuesta oculta)")
    async def anagrama(self, i: discord.Interaction):
        words = ["discord", "servidor", "amigos", "aventura", "estrella", "planeta", "teclado", "ventana", "programa", "chocolate"]
        word = random.choice(words); chars = list(word); random.shuffle(chars)
        while "".join(chars) == word: random.shuffle(chars)
        await i.response.send_message(f"🔤 Ordena las letras: **{' '.join(chars)}**\n||Respuesta: {word}||")

    @juegosplus.command(name="frase", description="Recibir una frase positiva al azar")
    async def frase(self, i: discord.Interaction):
        quotes = ["Paso a paso también se llega lejos.", "Un buen comienzo puede ser pequeño.", "La práctica convierte lo difícil en familiar.", "Descansar también forma parte del progreso.", "Hoy puedes empezar de nuevo."]
        await i.response.send_message(f"💭 {random.choice(quotes)}")

    @juegosplus.command(name="emoji", description="Obtener una combinación aleatoria de emojis")
    async def emoji(self, i: discord.Interaction):
        pool = "😀 😎 🐸 🐱 🐼 🦊 🐙 🌟 🌈 🔥 🎮 🎲 🎧 🍕 🍉 🚀 🌙 🍀 💎 🧩".split()
        await i.response.send_message(" ".join(random.sample(pool, 5)))

    @juegosplus.command(name="color", description="Elegir un color aleatorio")
    async def color(self, i: discord.Interaction):
        name, code = random.choice([("Rojo", "#E74C3C"), ("Azul", "#3498DB"), ("Verde", "#2ECC71"), ("Violeta", "#9B59B6"), ("Dorado", "#F1C40F"), ("Turquesa", "#1ABC9C")])
        await i.response.send_message(f"🎨 **{name}** · `{code}`")

    @juegosplus.command(name="bingo", description="Sacar un número de bingo del 1 al 75")
    async def bingo(self, i: discord.Interaction):
        n = random.randint(1, 75); letter = "BINGO"[(n-1)//15]
        await i.response.send_message(f"🎱 **{letter}-{n}**")

    @juegosplus.command(name="equipo_aleatorio", description="Dividir nombres separados por coma en dos equipos")
    async def equipo_aleatorio(self, i: discord.Interaction, nombres: str):
        names = _parse_csv(nombres)
        if len(names) < 2: return await i.response.send_message("Pon al menos dos nombres separados por comas.", ephemeral=True)
        if len(names) > 40: return await i.response.send_message("Máximo 40 nombres.", ephemeral=True)
        random.shuffle(names); a = names[::2]; b = names[1::2]
        await i.response.send_message(f"🟥 **Equipo 1:** {_safe_text(', '.join(a), 700)}\n🟦 **Equipo 2:** {_safe_text(', '.join(b), 700)}")

    @juegosplus.command(name="contrasena", description="Generar una contraseña aleatoria (solo visible para ti)")
    async def contrasena(self, i: discord.Interaction, longitud: app_commands.Range[int, 12, 32] = 16):
        alphabet = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
        value = "".join(secrets.choice(alphabet) for _ in range(longitud))
        await i.response.send_message(f"Contraseña generada (guárdala en un lugar seguro):\n`{value}`", ephemeral=True)

    @juegosplus.command(name="azar_si_no", description="Dejar una decisión sencilla al azar")
    async def azar_si_no(self, i: discord.Interaction, pregunta: str):
        await i.response.send_message(f"🤔 **{_safe_text(pregunta, 250)}**\n{random.choice(['Sí ✅', 'No ❌', 'Quizá 🤷'])}")

async def setup(bot):
    await bot.add_cog(Pack50(bot))
