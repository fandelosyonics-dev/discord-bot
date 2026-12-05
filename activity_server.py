from pathlib import Path
from aiohttp import web

ACTIVITY_HTML = Path(__file__).parent / "activity" / "index.html"

async def activity_home(_request):
    if not ACTIVITY_HTML.is_file():
        raise web.HTTPServiceUnavailable(text="La actividad aún no está disponible.")
    return web.FileResponse(
        ACTIVITY_HTML,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )

async def health(_request):
    return web.json_response({"status": "ok", "activity": "TecnoBot Snake"})

def create_activity_app():
    app = web.Application()
    app.router.add_get("/", activity_home)
    app.router.add_get("/healthz", health)
    return app
