from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import select, func
from pydantic import BaseModel
from typing import List, Optional

from models import QueueItem, QueueStatus, Settings


class SongSchema(BaseModel):
    id: int
    title: str
    artist: str
    cover_url: Optional[str]
    youtube_id: Optional[str]


class QueueItemSchema(BaseModel):
    id: int
    status: str
    song: SongSchema


class QueueResponse(BaseModel):
    playing: Optional[QueueItemSchema]
    queue: List[QueueItemSchema]
    total_users: int
    total_songs: int
    accepting: bool


def create_api_router(
    session_maker: async_sessionmaker[AsyncSession],
    prefix: str = "/api",
) -> APIRouter:
    """Create a FastAPI router bound to a specific bot database."""
    router = APIRouter(prefix=prefix)

    async def get_db_session():
        async with session_maker() as session:
            yield session

    @router.get("/queue", response_model=QueueResponse)
    async def get_queue(session: AsyncSession = Depends(get_db_session)):
        playing_res = await session.execute(
            select(QueueItem)
            .where(QueueItem.status == QueueStatus.PLAYING)
            .order_by(QueueItem.id.asc())
            .limit(1)
        )
        playing = playing_res.scalar_one_or_none()

        queue_res = await session.execute(
            select(QueueItem)
            .where(QueueItem.status == QueueStatus.PENDING)
            .order_by(QueueItem.id.asc())
            .limit(20)
        )
        queue = queue_res.scalars().all()

        total_users_res = await session.execute(
            select(func.count(func.distinct(QueueItem.user_id))).where(
                QueueItem.status.in_([QueueStatus.PENDING, QueueStatus.PLAYING])
            )
        )
        total_users = total_users_res.scalar() or 0

        total_songs_res = await session.execute(
            select(func.count(QueueItem.id)).where(
                QueueItem.status.in_([QueueStatus.PENDING, QueueStatus.PLAYING])
            )
        )
        total_songs = total_songs_res.scalar() or 0

        setting_res = await session.execute(
            select(Settings).where(Settings.key == "accepting_new_songs")
        )
        setting = setting_res.scalar_one_or_none()
        accepting = not (setting and setting.value == "false")

        def format_item(item):
            return {
                "id": item.id,
                "status": item.status,
                "song": {
                    "id": item.song.id,
                    "title": item.song.title,
                    "artist": item.song.artist,
                    "cover_url": item.song.cover_url,
                    "youtube_id": item.song.youtube_id,
                },
            }

        for item in queue:
            await session.refresh(item, ["song"])

        if playing:
            await session.refresh(playing, ["song"])

        return {
            "playing": format_item(playing) if playing else None,
            "queue": [format_item(i) for i in queue],
            "total_users": total_users,
            "total_songs": total_songs,
            "accepting": accepting,
        }

    @router.post("/next")
    async def next_song(session: AsyncSession = Depends(get_db_session)):
        playing_res = await session.execute(
            select(QueueItem).where(QueueItem.status == QueueStatus.PLAYING)
        )
        for p in playing_res.scalars():
            p.status = QueueStatus.PLAYED

        next_res = await session.execute(
            select(QueueItem)
            .where(QueueItem.status == QueueStatus.PENDING)
            .order_by(QueueItem.id.asc())
            .limit(1)
        )
        next_item = next_res.scalar_one_or_none()

        if next_item:
            next_item.status = QueueStatus.PLAYING

        await session.commit()
        return {"status": "ok"}

    @router.post("/pause")
    async def pause_song(session: AsyncSession = Depends(get_db_session)):
        return {"status": "ok"}

    @router.post("/clear")
    async def clear_queue(session: AsyncSession = Depends(get_db_session)):
        items_res = await session.execute(
            select(QueueItem).where(
                QueueItem.status.in_([QueueStatus.PENDING, QueueStatus.PLAYING])
            )
        )
        for i in items_res.scalars():
            i.status = QueueStatus.SKIPPED
        await session.commit()
        return {"status": "ok"}

    @router.post("/toggle_accepting")
    async def toggle_accepting(session: AsyncSession = Depends(get_db_session)):
        setting_res = await session.execute(
            select(Settings).where(Settings.key == "accepting_new_songs")
        )
        setting = setting_res.scalar_one_or_none()

        if not setting:
            setting = Settings(key="accepting_new_songs", value="false")
            session.add(setting)
        else:
            setting.value = "true" if setting.value == "false" else "false"

        await session.commit()
        return {"accepting": setting.value == "true"}

    return router
