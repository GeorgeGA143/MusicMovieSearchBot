import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendAudio
from aiogram.types import Update

from app.bot.guard import UpdateGuard
from app.bot.movies import router
from app.services.delivery import Transfers
from app.storage import Storage


@pytest.mark.asyncio
async def test_replayed_collection_and_second_process(tmp_path):
    update = Update.model_validate({"update_id": 7, "message": {
        "message_id": 1, "date": 0, "chat": {"type": "private", "id": 12},
        "from": {"id": 12, "first_name": "User", "is_bot": False}, "text": "/collection"}})
    bot = Bot("1234:dummy")
    dp = Dispatcher()
    dp.include_router(router)
    async with Storage.open(tmp_path, bot.id) as store:
        with pytest.raises(SystemExit):
            async with Storage.open(tmp_path, bot.id):
                pass
        dp.update.outer_middleware(UpdateGuard(store))
        with patch.object(type(bot.session), "make_request", new_callable=AsyncMock) as api:
            await asyncio.gather(dp.feed_update(bot, update), dp.feed_update(bot, update))
            api.assert_awaited_once()
    async with Storage.open(tmp_path, bot.id) as store:
        assert not await store.claim(7)
        assert await store.claim(8)


@pytest.mark.asyncio
async def test_cache_restart_and_repair(tmp_path):
    sent = SimpleNamespace(audio=SimpleNamespace(file_id="first"))
    upload = AsyncMock(return_value=sent)
    cached = AsyncMock()
    async with Storage.open(tmp_path, 1) as store:
        await Transfers(store).cached_send("track", cached, upload, "audio")
    async with Storage.open(tmp_path, 1) as store:
        delivery = Transfers(store)
        await delivery.cached_send("track", cached, upload, "audio")
        cached.assert_awaited_once_with("first")
        upload.assert_awaited_once()
        cached.side_effect = TelegramBadRequest(SendAudio(chat_id=1, audio="first"), "wrong file identifier")
        sent.audio.file_id = "second"
        await delivery.cached_send("track", cached, upload, "audio")
        assert await store.lookup("track") == "second"


@pytest.mark.asyncio
async def test_transfer_limits_cancel_and_cleanup():
    def callback(uid):
        return SimpleNamespace(
            from_user=SimpleNamespace(id=uid),
            answer=AsyncMock(),
            message=SimpleNamespace(chat=SimpleNamespace(id=1),
            message_id=7, 
            answer=AsyncMock())
        )
    delivery = Transfers(None, capacity=1)
    entered = asyncio.Event()

    async def hold():
        entered.set()
        await asyncio.Event().wait()

    first = callback(1)
    task = asyncio.create_task(delivery.run(first, "film", hold))
    await entered.wait()
    skipped = AsyncMock()
    await delivery.run(first, "film", skipped)
    await delivery.run(callback(2), "song", skipped)
    skipped.assert_not_awaited()
    assert delivery.cancel(1, 1)
    await task
    await delivery.run(callback(2), "song", skipped)
    skipped.assert_awaited_once()
    assert not delivery.active and not delivery.locks


@pytest.mark.asyncio
async def test_interrupted_download_retries_before_send():
    from aiohttp import ClientPayloadError
    from app.services.delivery import retry_download

    download = AsyncMock(side_effect=[ClientPayloadError(), None])
    with patch("app.services.delivery.asyncio.sleep", new_callable=AsyncMock):
        await retry_download(download)
    assert download.await_count == 2


@pytest.mark.asyncio
async def test_spam_limit_preserves_cancel(tmp_path):
    async with Storage.open(tmp_path, 1) as store:
        guard = UpdateGuard(store)
        handler = AsyncMock()
        msg = SimpleNamespace(text="/movie фильм", from_user=SimpleNamespace(id=1))
        for i in range(7):
            await guard(handler, SimpleNamespace(update_id=i, message=msg, callback_query=None), {})
        assert handler.await_count == 5
        msg.text = "/cancel"
        await guard(handler, SimpleNamespace(update_id=7, message=msg, callback_query=None),
                    {"transfers": SimpleNamespace(active={1: True})})
        assert handler.await_count == 6
