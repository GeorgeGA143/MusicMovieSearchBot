import asyncio

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery,
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiohttp import ClientError, ClientSession

from app.bot.keyboards import track_choices
from app.providers.film_library import COLLECTION
from app.providers.jamendo import JamendoError
from app.providers.tmdb import TMDB
from app.services.delivery import Transfers, send_film
from app.services.intent import GeminiUnavailable, IntentSearch

router = Router()
PAGE_SIZE = 12
FILTER_PREFIX = "\n🔎 "


def keyboard(buttons):
    return InlineKeyboardMarkup(inline_keyboard=[[button] for button in buttons])


def choice(title, movie_id):
    return InlineKeyboardButton(text=title, callback_data=f"movie:{movie_id}")


@router.message(Command("ai"))
async def ai_search(message: Message, command: CommandObject, intent_search: IntentSearch):
    query = (command.args or "").strip()
    if not 1 <= len(query) <= 500:
        await message.answer("✨ Поиск по описанию\n\nНапример: /ai фильм про метеоролога, который снова проживает один день.\nДо 500 символов.")
        return
    await answer_ai(message, query, intent_search)


@router.message(F.text, ~F.text.startswith("/"), F.reply_to_message.text.startswith("Поиск по описанию · "))
async def refine_ai(message: Message, intent_search: IntentSearch):
    previous = message.reply_to_message
    if previous.from_user is None or previous.from_user.id != message.bot.id:
        return
    original = previous.text.partition("\n")[0].removeprefix("Поиск по описанию · ")
    query = f"{original} {message.text.strip()}"
    if len(query) > 800:
        await message.answer("Начните новый поиск через /ai и сократите описание.")
        return
    await answer_ai(message, query, intent_search)


async def answer_ai(message, query, intent_search):
    try:
        async with asyncio.timeout(45):
            result = await intent_search.resolve(query)
    except (GeminiUnavailable, ClientError, TimeoutError, ValueError, JamendoError):
        await message.answer("Поиск по описанию временно недоступен. Попробуйте /movie название или отправьте имя исполнителя.")
        return
    if result.movies:
        buttons = [choice(f"{m['title']} · {m.get('release_date', '')[:4]}", m["id"]) for m in result.movies]
        await message.answer("✨ Поиск по описанию\n\nВозможные фильмы", reply_markup=keyboard(buttons))
    elif result.tracks:
        await message.answer("✨ Поиск по описанию\n\nВозможные треки", reply_markup=track_choices(result.tracks[:5]))
    elif result.clarify:
        context = " ".join(query.split())
        await message.answer(
            f"Поиск по описанию · {context}\n{result.note}",
            reply_markup=ForceReply(selective=True),
            reply_to_message_id=message.message_id
        )
    else:
        await message.answer(result.note)


def collection_page(query: str, page: int, chat_only: bool, film_limit: int):
    search = query.casefold().replace("ё", "е")
    films = [
        (mid, film) for mid, film in COLLECTION.items()
        if search in f"{film.title} {film.alias}".casefold().replace("ё", "е")
    ]
    if not films:
        return "В коллекции нет совпадений. Попробуйте /collection без фильтра.", None

    available = [(mid, film) for mid, film in films if film.size <= film_limit]
    show_switch = 0 < len(available) < len(films)
    chat_only = chat_only and show_switch
    if chat_only:
        films = available
    pages = (len(films) + PAGE_SIZE - 1) // PAGE_SIZE
    page = max(0, min(page, pages - 1))
    start = page * PAGE_SIZE
    rows = [[choice(film.title, mid)] for mid, film in films[start:start + PAGE_SIZE]]

    def navigate(label, target, only):
        return InlineKeyboardButton(text=label, callback_data=f"collection:{target}:{int(only)}")

    if pages > 1:
        rows.append([
            navigate(label, page + step, chat_only)
            for step, label in [(-10, "« 10"), (-1, "←"), (1, "→"), (10, "10 »")]
            if 0 <= page + step < pages
        ])
    if show_switch:
        label = "Показать все" if chat_only else f"Только с отправкой в чат · {len(available)}"
        rows.append([navigate(label, 0, not chat_only)])
    heading = "Фильмы с отправкой в чат" if chat_only else "Коллекция фильмов"
    text = f"🍿 {heading} · {len(films)}\nСтраница {page + 1} из {pages}"
    if not available:
        text += "\nДоступно только скачивание у источника."
    # Keep the filter in the message so paging survives restarts and long UTF-8 queries.
    text += FILTER_PREFIX + query if query else "\nПоиск по названию или году — /collection 1926"
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("collection"))
async def collection(message: Message, command: CommandObject, film_limit: int = 50_000_000):
    query = " ".join((command.args or "").split())
    text, markup = collection_page(query, 0, False, film_limit)
    await message.answer(text, reply_markup=markup)


@router.callback_query(F.data.regexp(r"^collection:[0-9]+:[01]$"))
async def browse_collection(callback: CallbackQuery, film_limit: int):
    await callback.answer()
    message = callback.message
    if not isinstance(message, Message):
        return
    _, page, only = callback.data.split(":")
    query = (message.text or "").partition(FILTER_PREFIX)[2]
    text, markup = collection_page(query, int(page), only == "1", film_limit)
    if text != message.text or markup != message.reply_markup:
        await message.edit_text(text, reply_markup=markup)


@router.message(Command("movie"))
async def search_movies(message: Message, command: CommandObject, tmdb: TMDB):
    query = (command.args or "").strip()
    if not 1 <= len(query) <= 200:
        await message.answer("🎬 Поиск фильма\n\nВведите команду с названием, например /movie Матрица")
        return
    try:
        movies = await tmdb.search(query)
    except (ClientError, TimeoutError):
        await message.answer("TMDB временно недоступен.")
        return
    if not movies:
        await message.answer("Фильмов с таким названием не найдено. Для поиска по описанию используйте /ai описание.")
        return
    buttons = [choice(f"{m['title']} · {m.get('release_date', '')[:4]}", m["id"]) for m in movies]
    await message.answer("🎬 Результаты поиска\n\nВыберите фильм, чтобы открыть карточку.", reply_markup=keyboard(buttons))


@router.callback_query(F.data.regexp(r"^movie:[0-9]+$"))
async def details(callback: CallbackQuery, tmdb: TMDB, film_limit: int):
    await callback.answer()
    message = callback.message
    if not isinstance(message, Message):
        return
    mid = int(callback.data.split(":")[1])
    film = COLLECTION.get(mid)
    buttons = []
    if film:
        if film.size <= film_limit:
            buttons.append(InlineKeyboardButton(
                text=f"Получить в чат · {film.size / 1e6:.0f} МБ",
                callback_data=f"video:{mid}")
            )
        buttons.append(InlineKeyboardButton(text="Скачать MP4 у источника", url=film.url))
    buttons.append(InlineKeyboardButton(text="Страница в TMDB", url=f"https://www.themoviedb.org/movie/{mid}"))
    markup = keyboard(buttons)
    try:
        movie = await tmdb.get(f"/movie/{mid}")
    except (ClientError, TimeoutError):
        await message.answer(film.title if film else "Карточка TMDB временно недоступна.", reply_markup=markup)
        return
    title = f"{movie['title']} ({movie.get('release_date', '')[:4]})"
    caption = "🎬 " + title + "\n\n" + (movie.get("overview") or "Описание пока отсутствует.")[:700]
    if not film:
        caption += "\nВ коллекции пока нет копии для скачивания."
    if movie.get("poster_path"):
        try:
            await message.answer_photo(
                "https://image.tmdb.org/t/p/w500" + movie["poster_path"],
                caption=caption, reply_markup=markup
            )
            return
        except TelegramBadRequest:
            pass
    await message.answer(caption, reply_markup=markup)


@router.message(Command("cancel"))
async def cancel(message: Message, transfers: Transfers):
    if not transfers.cancel(message.chat.id, message.from_user.id):
        await message.answer("Активных загрузок нет.")


@router.callback_query(F.data.regexp(r"^video:[0-9]+$"))
async def deliver(callback: CallbackQuery, media_session: ClientSession, film_limit: int, transfers: Transfers):
    message = callback.message
    if not isinstance(message, Message):
        await callback.answer()
        return
    film = COLLECTION.get(int(callback.data.split(":")[1]))
    if not film or film.size > film_limit:
        await callback.answer("Копия недоступна для отправки.", show_alert=True)
        return
    key = f"video:{film.url}:{film.size}"
    caption = f"{film.title}\n{film.credit}"

    async def deliver_file():
        status = await message.answer("🎬 Готовлю фильм…\n\nДля отмены отправьте /cancel")

        async def upload():
            await status.edit_text("⬇️ Скачиваю фильм…\n\nДля отмены отправьте /cancel")
            return await send_film(message, status, film, media_session, film_limit)

        try:
            await transfers.cached_send(
                key, lambda fid: message.answer_video(fid, caption=caption),
                upload, "video"
            )
        except (ClientError, TimeoutError, ValueError, OSError, TelegramAPIError):
            await status.edit_text(f"Не удалось подтвердить отправку. Скачать у источника: {film.url}")
        except asyncio.CancelledError:
            await status.edit_text("Загрузка остановлена.")
        else:
            await status.edit_text("✅ Фильм отправлен.")

    await transfers.run(callback, key, deliver_file)
