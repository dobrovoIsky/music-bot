import asyncio
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import httpx

from api import create_api_router
from bot import BotProfile, load_bot_profiles
from database import create_db, init_db
from handlers import create_bot_router

logger = logging.getLogger(__name__)
KEEP_ALIVE_INTERVAL = 10 * 60  # 10 minutes

profiles = load_bot_profiles()
runtimes = []
for profile in profiles:
    db_engine, session_maker = create_db(profile.db_url)
    if profile.bot and profile.dp:
        profile.dp.include_router(
            create_bot_router(
                session_maker=session_maker,
                owner_id_getter=profile.owner_chat_id,
                brand_name=profile.brand_name,
            )
        )
    runtimes.append((profile, db_engine, session_maker))


async def self_ping_task():
    """Ping our own /health endpoint every 10 min to prevent Render from sleeping."""
    await asyncio.sleep(30)
    base_url = os.getenv("RENDER_EXTERNAL_URL", "http://localhost:8000")
    health_url = f"{base_url}/health"
    while True:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(health_url)
                print(f"[keep-alive] GET {health_url} -> {resp.status_code}")
        except Exception as e:
            print(f"[keep-alive] ping failed: {e}")
        await asyncio.sleep(KEEP_ALIVE_INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    bot_tasks = []
    for profile, db_engine, _ in runtimes:
        await init_db(db_engine)
        if profile.bot and profile.dp:
            task = asyncio.create_task(
                profile.dp.start_polling(profile.bot, handle_signals=False)
            )
            bot_tasks.append((profile, task))
            print(
                f"[bot:{profile.key}] polling started "
                f"(panel={profile.panel_path}, brand={profile.brand_name})"
            )
        else:
            print(
                f"[bot:{profile.key}] token not configured; "
                f"skipping Telegram polling (panel={profile.panel_path})"
            )

    ping_task = asyncio.create_task(self_ping_task())

    yield

    ping_task.cancel()
    for _, task in bot_tasks:
        task.cancel()
    await asyncio.gather(
        ping_task, *(task for _, task in bot_tasks), return_exceptions=True
    )
    for profile, _ in bot_tasks:
        if profile.bot:
            await profile.bot.session.close()
    for _, db_engine, _ in runtimes:
        await db_engine.dispose()


app = FastAPI(lifespan=lifespan)

os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="static")


def register_panel_routes(target_app: FastAPI, profile: BotProfile):
    async def serve_panel(request: Request):
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "site_title": profile.site_title,
                "brand_name": profile.brand_name,
                "brand_subtitle": profile.brand_subtitle,
                "api_base": profile.api_prefix,
            },
        )

    target_app.add_api_route(profile.panel_path, serve_panel, methods=["GET"])
    if profile.panel_path != "/":
        target_app.add_api_route(f"{profile.panel_path}/", serve_panel, methods=["GET"])


for profile, _, session_maker in runtimes:
    app.include_router(create_api_router(session_maker, prefix=profile.api_prefix))
    register_panel_routes(app, profile)


@app.get("/health")
async def health_check():
    """Health check endpoint — used by keep-alive pings and external monitors."""
    return JSONResponse({"status": "ok"})


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port)
