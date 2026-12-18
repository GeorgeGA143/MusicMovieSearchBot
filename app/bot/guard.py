from collections import OrderedDict, deque
from time import monotonic

from aiogram import BaseMiddleware


class UpdateGuard(BaseMiddleware):
    def __init__(self, storage):
        self.storage = storage
        self.recent = OrderedDict()

    async def __call__(self, handler, event, data):
        if not await self.storage.claim(event.update_id):
            return
        incoming = event.callback_query or event.message
        if incoming is None or not incoming.from_user:
            return await handler(event, data)
        transfers = data.get("transfers")
        if (event.message and (event.message.text or "").split("@")[0] == "/cancel"
                and transfers and incoming.from_user.id in transfers.active):
            return await handler(event, data)
        now = monotonic()
        while self.recent and next(iter(self.recent.values()))[-1] <= now - 5:
            self.recent.popitem(last=False)
        uid = incoming.from_user.id
        times = self.recent.setdefault(uid, deque())
        while times and times[0] <= now - 5:
            times.popleft()
        if len(times) >= 5:
            if event.callback_query:
                await incoming.answer("Слишком часто. Попробуйте через несколько секунд.")
            return
        times.append(now)
        self.recent.move_to_end(uid)
        return await handler(event, data)
