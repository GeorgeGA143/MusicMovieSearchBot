from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.models import Track


def track_choices(tracks: list[Track]) -> InlineKeyboardMarkup:
    rows = []
    for track in tracks:
        minutes, seconds = divmod(track.duration, 60)
        label = f"{track.artist_name} — {track.name} · {minutes}:{seconds:02d}"
        if track.downloadable:
            button = InlineKeyboardButton(text=label, callback_data=f"track:{track.id}")
        else:
            button = InlineKeyboardButton(text=f"{label} ↗", url=track.shareurl)
        rows.append([button])
    return InlineKeyboardMarkup(inline_keyboard=rows)
