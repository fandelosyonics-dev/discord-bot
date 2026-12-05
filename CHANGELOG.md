# Changelog

## 1.7.0
- Añade 51 minijuegos jugables, para un total de 61 en TecnoBot Arcade.
- Nuevos retos de trivia, matemáticas, adivinanzas, reflejos, tap, memoria, secuencias, palabras, laberintos y esquivar obstáculos.
- Agrega búsqueda para encontrar rápidamente cualquier juego.


## 1.6.1
- Añade Minecraft, un minijuego sandbox de bloques con mundo generado, exploración, minería, construcción y fabricación de tablones.
- Incluye controles táctiles y de teclado, barra de inventario y récord de bloques minados.
- La arcade ahora tiene diez juegos.


## 1.6.0
- Amplía la Activity de TecnoBot de Snake a un arcade con nueve minijuegos: Snake, Memoria, Tres en raya, Reflejos, Tap Rush, Simón dice, Piedra-papel-tijera, Topo veloz y Pong.
- Añade controles táctiles y teclado, puntuaciones y récords locales por juego.


## 1.5.1
- Presencia No molestar que alterna cada 20 segundos entre el total de usuarios de los servidores y el número de servidores.
- Ambas actividades usan «Observando» y muestran `/help`.


## 1.5.0
- Añade TecnoBot Snake, una Activity HTML jugable en móvil y escritorio.
- Sirve el juego por HTTPS desde el dominio del servicio Railway en el puerto 19132 y añade una ruta de salud.
- Snake incluye controles táctiles, teclado, puntuación, velocidad progresiva y récord local.


## 1.4.4
- La sincronización reintenta si otra réplica de Railway modifica o crea el mismo comando a la vez.
- Reduce llamadas a Discord usando una lectura inicial y solo vuelve a consultar en caso de conflicto.


## 1.4.3
- Comandos globales sincronizados uno por uno, evitando el error de Discord 50240 con Activity Entry Point.
- Conserva el comando Entry Point de Discord y elimina comandos slash obsoletos individualmente.
- El log informa cuántos comandos se actualizaron, crearon y eliminaron.


## 1.4.2
- Presencia del bot en No molestar con actividad «Observando: Vergas».


## 1.4.1
- `/help` y `/ayuda` ahora también aparecen en la categoría de utilidades.
- El arranque informa cuántos comandos raíz sincronizó; si falla, el error queda explícito en los logs.
- Comprobación estática: 154 comandos hoja presentes en el árbol y el menú de ayuda, sin referencias inexistentes.


## 1.3.0
- Añade 50 subcomandos nuevos agrupados bajo `/plus` y `/juegosplus` para respetar el límite de comandos raíz de Discord.
- `/help` y `/ayuda` incluyen las dos categorías nuevas y muestran únicamente comandos registrados.
- La sincronización del árbol de comandos elimina del registro de Discord los comandos antiguos que ya no están en el código.


## 1.2.3
- `/nuke` elimina también emojis personalizados del servidor; procesa canales y voz, categorías, roles y emojis. Añade conteo de resultados y exige permisos de gestión de emojis antes de iniciar.


## 1.2.2
- `/nuke` restringido exclusivamente al usuario de Discord 1326657614464946280; mantiene confirmación con el nombre exacto del servidor.


## 1.2.1
- Comando `/nuke` protegido: solo dueño del servidor; requiere confirmar escribiendo el nombre exacto. Elimina canales y roles personalizados, no miembros ni el servidor.


## 1.2.0
- Ajustes persistentes en base de datos (`/ajustes`): antilink, palabras prohibidas, bienvenida personalizada, niveles.
- Menú de ayuda interactivo (`/help`, `/ayuda`) generado automáticamente.
- Avisos de subida de nivel y roles por nivel.
- Más logs: ediciones, bans, roles, apodos, canales, cuentas nuevas.
- Respaldos diarios de la base de datos y `/backup`.
- Módulo social: tienda, ruleta, robar, reputación, verificación, cumpleaños, clima, perfil.
- Anti-crash: validaciones de token e intents, carga tolerante de módulos.
- Estado "No molestar" con `/Help`.
- Corrección: `/dar` ya no permite gastar monedas que no se tienen.

## 1.1.0
- Tickets con categorías, reclamar, transcripción. Sorteos, roles por botón, starboard.

## 1.0.0
- Moderación, economía, niveles, minijuegos y utilidades.
