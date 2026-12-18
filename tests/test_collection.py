from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from urllib.parse import urlsplit

import pytest
from aiogram.types import Message

from app.bot.movies import PAGE_SIZE, browse_collection, collection_page, details
from app.providers.film_library import COLLECTION, FilmCopy
from evaluation.check_collection import check_copy

CLOUD = 50_000_000
LOCAL = 2_000_000_000


def buttons(markup):
    return [button.callback_data for row in markup.inline_keyboard for button in row]


def test_collection_metadata():
    urls = set()
    for mid, film in COLLECTION.items():
        assert isinstance(mid, int) and mid > 0
        assert film.title and film.credit and 0 < film.size <= LOCAL
        assert len(f"{film.title}\n{film.credit}") <= 1024
        url = urlsplit(film.url)
        assert url.scheme == "https" and url.hostname and url.path.endswith(".mp4")
        assert film.url not in urls
        urls.add(film.url)


@pytest.mark.parametrize("limit,only", [(LOCAL, False), (CLOUD, False), (CLOUD, True)])
def test_pages_cover_matching_films_once(limit, only):
    expected = [mid for mid, film in COLLECTION.items() if not only or film.size <= limit]
    seen = []
    for page in range((len(expected) + PAGE_SIZE - 1) // PAGE_SIZE):
        _, markup = collection_page("", page, only, limit)
        data = buttons(markup)
        assert all(len(value.encode()) <= 64 for value in data)
        mids = [int(value.split(":")[1]) for value in data if value.startswith("movie:")]
        assert 1 <= len(mids) <= PAGE_SIZE
        seen.extend(mids)
        assert (f"collection:{page + 1}:{int(only)}" in data) == (len(seen) < len(expected))
        assert (f"collection:{page - 1}:{int(only)}" in data) == (page > 0)
    assert seen == expected


def test_collection_filter_and_cloud_switch():
    _, results = collection_page("2008", 0, False, CLOUD)
    assert "collection:0:1" in buttons(results)
    _, small = collection_page("2008", 0, True, CLOUD)
    assert "movie:10378" in buttons(small)
    assert "movie:20529" not in buttons(small)
    assert "collection:0:0" in buttons(small)
    for query in ("сита ПОЕТ", "Sita Sings"):
        text, match = collection_page(query, 0, False, CLOUD)
        assert buttons(match) == ["movie:20529"]
        assert "у источника" in text
    assert collection_page("missing film 9999", 0, False, LOCAL)[1] is None


@pytest.mark.asyncio
async def test_page_callback_keeps_filter():
    message = Mock(spec=Message)
    message.edit_text = AsyncMock()
    message.text, message.reply_markup = collection_page("1940", 0, False, LOCAL)
    assert "collection:1:0" in buttons(message.reply_markup)
    callback = SimpleNamespace(message=message, data="collection:1:0", answer=AsyncMock())
    await browse_collection(callback, LOCAL)
    callback.answer.assert_awaited_once()
    text, markup = collection_page("1940", 1, False, LOCAL)
    message.edit_text.assert_awaited_once_with(text, reply_markup=markup)


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [CLOUD, LOCAL])
async def test_archived_movie_card_when_tmdb_times_out(limit):
    message = Mock(spec=Message)
    message.answer = AsyncMock()
    callback = SimpleNamespace(message=message, data="movie:19", answer=AsyncMock())
    tmdb = SimpleNamespace(get=AsyncMock(side_effect=TimeoutError))
    await details(callback, tmdb, limit)
    markup = message.answer.await_args.kwargs["reply_markup"]
    assert COLLECTION[19].url in [b.url for row in markup.inline_keyboard for b in row]
    assert ("video:19" in buttons(markup)) == (limit == LOCAL)


@pytest.mark.asyncio
@pytest.mark.parametrize("status,reported_size,signature,valid", [
    (206, 500, b"ftyp", True),
    (200, 500, b"ftyp", True),
    (206, 501, b"ftyp", False),
    (200, 500, b"html", False),
])
async def test_check_copy(status, reported_size, signature, valid):
    film = FilmCopy("Test", "https://example.org/movie.mp4", 500, "Test")
    session = Mock()
    response = AsyncMock()
    response.status = status
    response.headers = {"Content-Range": f"bytes 0-31/{reported_size}"}
    response.content_length = 32 if status == 206 else reported_size
    response.raise_for_status = Mock()
    response.content.readexactly.return_value = b"0000" + signature + bytes(24)
    session.get.return_value = AsyncMock()
    session.get.return_value.__aenter__.return_value = response
    if valid:
        await check_copy(session, film)
        response.content.readexactly.assert_awaited_once_with(32)
    else:
        with pytest.raises(ValueError):
            await check_copy(session, film)
    session.get.assert_called_once_with(film.url, headers={"Range": "bytes=0-31"})
