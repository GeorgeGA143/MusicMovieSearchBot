import asyncio
import logging

from aiogram import Dispatcher
from aiogram.types import BotCommand, MenuButtonCommands
from aiohttp import ClientSession, ClientTimeout

from app.bot.guard import UpdateGuard
from app.bot.handlers import router
from app.bot.movies import router as movie_router
from app.config import (
    BOT_TOKEN,
    GEMINI_API_KEY,
    JAMENDO_ID,
    JAMENDO_URL,
    TMDB_TOKEN,
    TMDB_URL,
)
from app.launch import DATA, connected_bot, options
from app.providers.jamendo import Jamendo
from app.providers.tmdb import TMDB
from app.services.delivery import Transfers
from app.services.intent import IntentSearch
from app.storage import Storage


async def main():
    dispatcher = Dispatcher()
    dispatcher.include_router(movie_router)
    dispatcher.include_router(router)
    args = options()
    required = {"BOT_TOKEN": BOT_TOKEN, "JAMENDO_ID": JAMENDO_ID, "TMDB_TOKEN": TMDB_TOKEN}
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise SystemExit("Заполните в окружении или .env: " + ", ".join(missing))
    from aiogram.utils.token import TokenValidationError, extract_bot_id
    try:
        bot_id = extract_bot_id(BOT_TOKEN)
    except TokenValidationError:
        raise SystemExit("Проверьте формат BOT_TOKEN.") from None
    async with (
        Storage.open(DATA, bot_id) as storage,
        connected_bot(BOT_TOKEN, args) as bot,
        ClientSession(timeout=ClientTimeout(total=120)) as session
    ):
        commands = {
            "start": "Запустить бота",
            "movie": "Поиск фильма по названию",
            "ai": "Найти фильм или песню с помощью ИИ",
            "collection": "Фильмы доступные для скачивания",
            "cancel": "Остановить загрузку"
        }
        await bot.set_my_commands([BotCommand(command=k, description=v) for k, v in commands.items()])
        await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
        jamendo = Jamendo(session, JAMENDO_URL, str(JAMENDO_ID))
        tmdb = TMDB(session, TMDB_URL, TMDB_TOKEN)
        intent_search = IntentSearch(session, GEMINI_API_KEY, tmdb, jamendo)
        dispatcher.update.outer_middleware(UpdateGuard(storage))
        await dispatcher.start_polling(
            bot, jamendo=jamendo, tmdb=tmdb, intent_search=intent_search,
            transfers=Transfers(storage), media_session=session,
            film_limit=2_000_000_000 if args.mode == "local" else 50_000_000,
            close_bot_session=False
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
