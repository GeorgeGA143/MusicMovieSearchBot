from pathlib import Path
from tempfile import TemporaryDirectory

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, FSInputFile, Message
from aiohttp import ClientError

from app.bot.keyboards import track_choices
from app.providers.jamendo import Jamendo, JamendoError
from app.services.delivery import Transfers, retry_download
from app.services.search import search_tracks

router = Router()
catalog_errors = (ClientError, TimeoutError, JamendoError, ValueError, KeyError)


@router.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🎧 Добро пожаловать! Я могу помочь вам найти трек или фильм и скачать его.\n"
        "Вот что именно я могу: \n\n"
        "🎵 Музыка · пришлите название трека или исполнителя и я предложу варианты для скачивания.\n"
        "↗️ Кнопки со стрелкой открывают Jamendo.\n\n"
        "🎬 /movie название — поиск фильма в TMDB\n"
        "🍿 /collection — фильмы для скачивания. Можно указать название или год, например /collection 1926\n"
        "✨ /ai описание — поиск фильма или песни с помощью ИИ.\n\n"
        "⏹ /cancel — остановить загрузку"
    )


@router.message(F.text)
async def search(message: Message, jamendo: Jamendo):
    query = message.text.strip()
    if not 1 <= len(query) <= 200:
        await message.answer("Введите от 1 до 200 символов для поиска.")
        return
    try:
        tracks = await search_tracks(jamendo, query)
    except catalog_errors:
        await message.answer("🎵 Jamendo сейчас недоступен\n\nПопробуйте ещё раз позже.")
        return
    if not tracks:
        await message.answer("🔎 Совпадений в Jamendo нет\n\nПопробуйте поиск только по названию или исполнителю.")
        return
    await message.answer(
        "🎵 Вот треки что я нашел\n\nВыберите запись ниже для просмотра/скачивания.",
        reply_markup=track_choices(tracks)
    )


@router.callback_query(F.data.regexp(r"^track:[0-9]+$"))
async def select_track(callback: CallbackQuery, jamendo: Jamendo, transfers: Transfers):
    message = callback.message
    if not isinstance(message, Message):
        await callback.answer()
        return
    track_id = callback.data.split(":", 1)[1]
    key = f"jamendo:mp3:{track_id}"
    await transfers.run(callback, key, lambda: deliver_track(message, track_id, jamendo, transfers, key))


async def deliver_track(message, track_id, jamendo, transfers, key):
    try:
        tracks = await jamendo.tracks(id=track_id)
    except catalog_errors:
        await message.answer("Не удалось получить трек из Jamendo. Попробуйте позже.")
        return
    if not tracks:
        await message.answer("Этот трек больше не найден в каталоге.")
        return
    track = tracks[0]
    if not track.downloadable:
        await message.answer(f"Трек доступен на странице Jamendo: {track.shareurl}")
        return
    caption = f"{track.artist_name} — {track.name}\n{track.shareurl}"
    if track.license_ccurl:
        caption += f"\nЛицензия: {track.license_ccurl}"

    async def send(audio):
        return await message.answer_audio(
            audio, title=track.name, performer=track.artist_name,
            duration=track.duration, caption=caption
        )

    async def upload():
        with TemporaryDirectory() as folder:
            path = Path(folder) / f"{track.id}.mp3"
            await retry_download(lambda: jamendo.download(track, path))
            return await send(FSInputFile(path))

    try:
        await transfers.cached_send(key, send, upload, "audio")
    except (ClientError, TimeoutError, JamendoError, OSError, TelegramAPIError):
        await message.answer(f"Не удалось подтвердить отправку. Страница трека: {track.shareurl}")
