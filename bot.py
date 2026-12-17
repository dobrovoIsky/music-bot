from dataclasses import dataclass
import logging
import os
from typing import Optional
from aiogram import Bot, Dispatcher
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


def _normalize_route(route: str, default: str) -> str:
    cleaned = (route or default).strip()
    if not cleaned:
        return default
    if not cleaned.startswith("/"):
        cleaned = f"/{cleaned}"
    return cleaned.rstrip("/") or "/"


def _clean_token(value: Optional[str]) -> Optional[str]:
    token = (value or "").strip().strip("\"'")
    if not token or token == "YOUR_TELEGRAM_BOT_TOKEN_HERE":
        return None
    return token


def parse_owner_id(env_name: str) -> Optional[int]:
    """Read an optional numeric Telegram user ID from an environment variable."""
    value = os.getenv(env_name, "").strip()
    try:
        return int(value) if value else None
    except ValueError:
        logger.error("%s must be a numeric Telegram user ID", env_name)
        return None


@dataclass
class BotProfile:
    """Configuration and runtime objects for a single driver bot instance."""

    key: str
    token: Optional[str]
    owner_env_var: str
    brand_name: str
    brand_subtitle: str
    panel_path: str
    db_url: str
    bot: Optional[Bot] = None
    dp: Optional[Dispatcher] = None
    init_error: Optional[str] = None

    @property
    def api_prefix(self) -> str:
        return "/api" if self.panel_path == "/" else f"{self.panel_path}/api"

    @property
    def site_title(self) -> str:
        return f"Taxi Music {self.brand_name} — Панель Водія"

    def owner_chat_id(self) -> Optional[int]:
        return parse_owner_id(self.owner_env_var)


def load_bot_profiles() -> list[BotProfile]:
    """Load primary and optional secondary (friend) bot profiles from environment."""
    friend_route = _normalize_route(os.getenv("FRIEND_ROUTE", "/friend"), "/friend")
    if friend_route == "/":
        friend_route = "/friend"

    profiles = [
        BotProfile(
            key="primary",
            token=_clean_token(os.getenv("BOT_TOKEN")),
            owner_env_var="OWNER_TELEGRAM_ID",
            brand_name=os.getenv("BRAND_NAME", "SONATA").strip() or "SONATA",
            brand_subtitle=os.getenv("BRAND_SUBTITLE", "TAXI MUSIC").strip() or "TAXI MUSIC",
            panel_path="/",
            db_url="sqlite+aiosqlite:///taxi_music.db",
        ),
        BotProfile(
            key="friend",
            token=_clean_token(os.getenv("FRIEND_BOT_TOKEN")),
            owner_env_var="FRIEND_OWNER_TELEGRAM_ID",
            brand_name=os.getenv("FRIEND_BRAND_NAME", "TAXI").strip() or "TAXI",
            brand_subtitle=os.getenv("FRIEND_BRAND_SUBTITLE", "TAXI MUSIC").strip() or "TAXI MUSIC",
            panel_path=friend_route,
            db_url="sqlite+aiosqlite:///taxi_music_friend.db",
        ),
    ]

    for profile in profiles:
        if profile.token:
            try:
                profile.bot = Bot(token=profile.token)
                profile.dp = Dispatcher()
            except Exception as exc:
                profile.init_error = f"{type(exc).__name__}: {exc}".replace(
                    profile.token, "***"
                )
                logger.error("Failed to initialize bot %s: %s", profile.key, profile.init_error)

    return profiles
