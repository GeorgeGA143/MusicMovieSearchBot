import asyncio
import re

from app.providers.jamendo import Jamendo


async def search_tracks(jamendo: Jamendo, query: str):
    parts = re.split(r"\s+[-–—]\s+", query, maxsplit=1)
    if len(parts) == 1:
        return await jamendo.tracks(search=query)
    first, second = parts
    groups = await asyncio.gather(
        jamendo.tracks(artist_name=first, name=second),
        jamendo.tracks(artist_name=second, name=first)
    )
    return list({track.id: track for group in groups for track in group}.values())[:5]
