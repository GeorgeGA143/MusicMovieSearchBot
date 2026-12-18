import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import aiofiles
from aiohttp import ClientConnectionError, ClientPayloadError, ClientSession, ClientTimeout
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import FSInputFile, Message

from app.providers.film_library import FilmCopy


async def retry_download(download):
    try:
        await download()
    except (ClientConnectionError, ClientPayloadError, TimeoutError):
        await asyncio.sleep(1)
        await download()


async def download_film(session, film, path, status):
    timeout = ClientTimeout(total=3600, sock_read=90)
    async with session.get(film.url, timeout=timeout) as response:
        response.raise_for_status()
        if response.content_length not in (None, film.size):
            raise ValueError("Размер копии изменился")
        size = 0
        last_edit = monotonic()
        async with aiofiles.open(path, "wb") as output:
            async for chunk in response.content.iter_chunked(256 * 1024):
                size += len(chunk)
                if size > film.size:
                    raise ValueError("Размер копии изменился")
                await output.write(chunk)
                if monotonic() - last_edit >= 8:
                    try:
                        await status.edit_text(f"Скачиваю фильм · {size * 100 // film.size}%")
                    except TelegramAPIError:
                        pass
                    last_edit = monotonic()
        if size != film.size:
            raise ClientPayloadError("Загрузка прервалась")


async def send_film(message: Message, status: Message, film: FilmCopy, session: ClientSession,
                    limit: int):
    if film.size > limit:
        raise ValueError("Файл превышает лимит сервера Telegram")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "film.mp4"
        await retry_download(lambda: download_film(session, film, path, status))
        await status.edit_text("Файл скачан. Загружаю видео в Telegram…")
        return await message.answer_video(
            FSInputFile(path, filename=film.title + ".mp4"),
            caption=f"{film.title}\n{film.credit}",
            request_timeout=3600
        )


class Transfers:
    def __init__(self, storage, capacity=2):
        self.storage = storage
        self.capacity = capacity
        self.active = {}
        self.locks = {}
        self.last_requests = {}

    async def run(self, callback, media_key, deliver):
        message = callback.message
        uid = callback.from_user.id
        now = monotonic()
        self.last_requests = {k: end for k, end in self.last_requests.items() if end > now}
        click = (uid, message.chat.id, message.message_id, media_key)
        if click in self.last_requests:
            await callback.answer("Запрос уже принят.")
            return
        if uid in self.active or len(self.active) >= self.capacity:
            await callback.answer("Загрузка уже идёт. Попробуйте позднее.")
            return
        self.last_requests[click] = now + 2
        lock = self.locks.setdefault(media_key, asyncio.Lock())
        task = asyncio.current_task()
        self.active[uid] = (message.chat.id, task, media_key)
        try:
            await callback.answer()
            async with lock:
                await deliver()
        except asyncio.CancelledError:
            await message.answer("Загрузка остановлена.")
        finally:
            self.active.pop(uid, None)
            if all(key != media_key for _, _, key in self.active.values()):
                self.locks.pop(media_key, None)

    def cancel(self, chat_id, uid):
        transfer = self.active.get(uid)
        if transfer and transfer[0] == chat_id:
            return transfer[1].cancel()
        return False

    async def cached_send(self, key, send_cached, upload, media_type):
        file_id = await self.storage.lookup(key)
        if file_id:
            try:
                await send_cached(file_id)
                return
            except TelegramBadRequest as exc:
                if not any(fragment in exc.message.lower() for fragment in
                           ("file identifier", "file_id", "file id", "file reference")):
                    raise
                await self.storage.forget(key)
        sent = await upload()
        await self.storage.save(key, getattr(sent, media_type).file_id)
