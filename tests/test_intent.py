from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from app.bot.movies import ai_search
from app.services.intent import IntentSearch


def service(data):
    session = MagicMock()
    response = session.post.return_value.__aenter__.return_value
    response.status = 200
    response.json = AsyncMock(return_value=data)
    return IntentSearch(session, "dummy", AsyncMock(), AsyncMock())


@pytest.mark.asyncio
async def test_no_candidates_from_api():
    with pytest.raises(ValidationError):
        await service({"candidates": []}).resolve("фильм")


@pytest.mark.asyncio
async def test_only_catalog_match_can_be_selected():
    payload = '{"kind":"movie","candidates":[{"title":"The Matrix","year":1999}]}'
    search = service({"candidates": [{"content": {"parts": [{"text": payload}]}}]})
    search.tmdb.search.return_value = [{"id": 1, "title": "Матрица времени", "original_title": "Before I Fall"}]
    message = AsyncMock()
    await ai_search(message, SimpleNamespace(args="фильм с таблетками"), search)
    search.tmdb.search.assert_any_await("The Matrix", year=1999)
    assert "TMDB" in message.answer.await_args.args[0]
    assert "inline_keyboard" not in message.answer.await_args.kwargs["reply_markup"].model_dump()
