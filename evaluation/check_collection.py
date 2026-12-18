"""Check a selection of TMDB IDs or the full catalog without downloading entire films."""

import argparse
import asyncio

from aiohttp import ClientError, ClientSession, ClientTimeout

from app.providers.film_library import COLLECTION, FilmCopy


async def check_copy(session: ClientSession, film: FilmCopy) -> None:
    async with session.get(film.url, headers={"Range": "bytes=0-31"}) as response:
        response.raise_for_status()
        if response.status == 206:
            content_range = response.headers.get("Content-Range", "")
            if content_range != f"bytes 0-31/{film.size}":
                raise ValueError(f"Content-Range {content_range!r}, ожидается размер {film.size}")
        elif response.status != 200 or response.content_length != film.size:
            raise ValueError(f"HTTP {response.status}, размер {response.content_length} вместо {film.size}")
        header = await response.content.readexactly(32)
        if header[4:8] != b"ftyp":
            raise ValueError("В начале файла отсутствует заголовок MP4 (ftyp)")


async def main() -> int:
    parser = argparse.ArgumentParser(description="Проверить ссылки, размеры и заголовки MP4 в COLLECTION")
    parser.add_argument("ids", nargs="*", type=int, help="ID фильмов в TMDB. Без аргументов — вся коллекция.")
    args = parser.parse_args()
    unknown = set(args.ids).difference(COLLECTION)
    if unknown:
        parser.error(f"Фильмов с такими ID нет в коллекции: {sorted(unknown)}")

    ids = list(dict.fromkeys(args.ids)) or list(COLLECTION)
    pending = iter(ids)
    checked = 0
    failures = 0

    async def worker(session):
        nonlocal checked, failures
        for mid in pending:
            try:
                await check_copy(session, COLLECTION[mid])
            except (ClientError, TimeoutError, asyncio.IncompleteReadError, ValueError) as exc:
                failures += 1
                print(f"{mid} · {COLLECTION[mid].title} · {type(exc).__name__} {exc}", flush=True)
            checked += 1
            if checked % 100 == 0:
                print(f"Проверено {checked} из {len(ids)}", flush=True)

    async with ClientSession(timeout=ClientTimeout(total=45)) as session:
        await asyncio.gather(*(worker(session) for _ in range(4)))
    print(f"Проверено: {len(ids)}. Ошибок: {failures}.")
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
