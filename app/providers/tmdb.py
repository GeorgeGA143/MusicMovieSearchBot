from aiohttp import ClientSession


class TMDB:
    def __init__(self, session: ClientSession, base_url: str, token: str):
        self.session = session
        self.base_url = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"}

    async def get(self, path: str, **params):
        async with self.session.get(
            self.base_url + path,
            headers=self.headers,
            params={"language": "ru-RU", **params}
        ) as response:
            response.raise_for_status()
            return await response.json()

    async def search(self, query: str, year: int | None = None, language: str = "ru-RU"):
        params = {"query": query, "language": language}
        if year:
            params["primary_release_year"] = str(year)
        data = await self.get("/search/movie", **params)
        return data["results"][:5]
