# Bot de Discord en español — v1.6.1

Bot con moderación, utilidades, economía, niveles, tickets, minijuegos y TecnoBot Arcade con diez juegos web: Snake, Memoria, Tres en raya, Reflejos, Tap Rush, Simón dice, Piedra-papel-tijera, Topo veloz, Pong y un sandbox de bloques estilo Minecraft. Su presencia alterna entre usuarios y servidores con `/help`. Comandos slash. Escribe `/ayuda` para ver todo.

## Instalar
```
pip install -r requirements.txt
echo 'DISCORD_TOKEN=tu_token' > .env
python setup_db.py   # opcional, el bot lo hace solo
python bot.py
```
Activa **Server Members Intent** y **Message Content Intent** en el portal de desarrolladores.
Nunca subas tu `.env` ni compartas tu token.

## Funciones
- **Moderación:** kick, ban, softban, timeout, warns (3 = aislamiento), clear, slowmode, lock/unlock, antilink, antispam, palabras prohibidas, snipe, logs.
- **Tickets:** panel con menú de categorías, reclamar, añadir/quitar usuarios, transcripción al cerrar.
- **Sorteos** con botón, reroll. **Roles por botón.** **Starboard.**
- **Economía y niveles:** daily, trabajar, apostar, XP por chatear.
- **Minijuegos:** tres en raya, blackjack, trivia, slots, adivina, ppt, 8ball y más.
- **Utilidades:** encuestas, recordatorios, calc, QR, AFK, info de usuario/servidor.

Configuración rápida (admin): `/config_bienvenida`, `/config_logs`, `/ticket_staff`, `/ticket_logs`, `/ticket_panel`.

## Activity: TecnoBot Arcade
La ficha de TecnoBot abre el arcade con diez minijuegos: Snake, Memoria, Tres en raya, Reflejos, Tap Rush, Simón dice, Piedra-papel-tijera, Topo veloz, Pong y un sandbox de bloques estilo Minecraft. En el sandbox puedes explorar, minar, colocar bloques y fabricar tablones. La página se sirve en `https://discord-bot-production-465bb218.up.railway.app/` y el chequeo de servicio está en `/healthz`. Para enlazarlo en Discord Developer Portal, agrega esa URL en `Activities` → `URL Mappings` del app TecnoBot y deja habilitado `Enable Activities`.

## Comandos v1.5.0
Se añadieron 50 subcomandos organizados bajo `/plus` (25 utilidades) y `/juegosplus` (25 juegos y comandos sociales). Usa `/help` o `/ayuda` para navegar por categorías. Al sincronizar, Discord sustituye los comandos registrados por los que existen actualmente en el código.

## Ajustes (admin)
`/ajustes antilink`, `palabra_add`, `palabra_quitar`, `palabras`, `bienvenida_mensaje` (usa {user} {server} {count}), `niveles_canal`, `nivel_rol`.
Todo se guarda en la base de datos y sobrevive reinicios. Respaldo automático diario en la carpeta `backups/` (7 últimos); `/backup` te manda uno.


`/nuke` es destructivo: solo el usuario de Discord con ID `1326657614464946280` puede usarlo y debe confirmar escribiendo el nombre exacto. Borra canales (texto y voz), categorías, roles personalizados y emojis del servidor; no elimina miembros, el servidor ni stickers.
