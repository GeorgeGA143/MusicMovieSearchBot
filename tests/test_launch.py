from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app import launch


@pytest.mark.asyncio
@pytest.mark.parametrize("source,target", [("cloud", "local"), ("local", "cloud"), ("local", "local")])
async def test_migration_without_network(monkeypatch, tmp_path, source, target):
    calls = []
    logout = AsyncMock(return_value=True)

    @asynccontextmanager
    async def server(needed, url):
        yield

    @asynccontextmanager
    async def client(token, mode, url):
        calls.append(mode)
        yield SimpleNamespace(log_out=logout)

    monkeypatch.setattr(launch, "DATA", tmp_path)
    monkeypatch.setattr(launch, "local_server", server)
    monkeypatch.setattr(launch, "client", client)
    args = SimpleNamespace(from_mode=source, mode=target)
    for _ in range(2):
        async with launch.connected_bot("123:dummy", args):
            pass
    assert calls == ([source] if source != target else []) + [target, target]
    assert logout.await_count == int(source != target)
