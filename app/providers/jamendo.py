from asyncio import IncompleteReadError
from pathlib import Path

import aiofiles
from aiohttp import ClientSession

from app.models import Track


class JamendoError(Exception):
    pass


class Jamendo:
    def __init__(self, session: ClientSession, base_url: str, client_id: str):
        self.session = session
        self.tracks_url = base_url.rstrip("/") + "/tracks/"
        self.client_id = client_id

    async def tracks(self, **filters: str) -> list[Track]:
        params = {"client_id": self.client_id, "format": "json",
                  "audioformat": "mp31", "limit": "5", **filters}
        async with self.session.get(self.tracks_url, params=params) as response:
            response.raise_for_status()
            data = await response.json()
        if data["headers"]["status"] != "success":
            raise JamendoError("Ошибка каталога Jamendo")
        return [Track.model_validate(item) for item in data["results"]]

    async def download(self, track: Track, path: Path) -> None:
        if not track.downloadable:
            raise JamendoError("Скачивание недоступно")
        async with self.session.get(track.audiodownload) as response:
            response.raise_for_status()
            try:
                header = await response.content.readexactly(3)
            except IncompleteReadError as exc:
                raise JamendoError("Неполный MP3-файл") from exc
            frame_sync = header[0] == 0xFF and header[1] & 0xE0 == 0xE0
            if header != b"ID3" and not frame_sync:
                raise JamendoError("Источник вернул файл другого формата")
            size = len(header)
            async with aiofiles.open(path, "wb") as output:
                await output.write(header)
                async for chunk in response.content.iter_chunked(65536):
                    size += len(chunk)
                    if size > 50_000_000:
                        raise JamendoError("Файл превышает лимит Telegram")
                    await output.write(chunk)
            if size == len(header):
                raise JamendoError("В файле отсутствует аудио")
