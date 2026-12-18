"""Run from the project root: .venv/bin/python -m evaluation.search"""
import asyncio
import json
from pathlib import Path
from time import monotonic

from aiohttp import ClientSession, ClientTimeout

from app.config import GEMINI_API_KEY, JAMENDO_ID, JAMENDO_URL, TMDB_TOKEN, TMDB_URL
from app.providers.jamendo import Jamendo
from app.providers.tmdb import TMDB
from app.services.intent import GeminiUnavailable, IntentSearch, MODEL
from app.services.search import search_tracks

# Expected movie IDs are TMDB IDs. For absent music, check identification separately.
CASES = [
    ("plot", "Программист выбирает красную таблетку и узнаёт, что мир ненастоящий", 603),
    ("plot", "Метеоролог снова и снова просыпается в один день на празднике сурка", 137),
    ("plot", "Воры во сне внедряют идею наследнику, в конце крутится волчок", 27205),
    ("plot", "Банкир в тюрьме годами роет ход за плакатом", 278),
    ("plot", "Земля в пыли, отец летит через червоточину и передаёт дочери сигнал через часы", 157336),
    ("plot", "Робот убирает мусор на пустой Земле и находит маленький росток", 10681),
    ("plot", "Жизнь мужчины с рождения снимают для телешоу, а он об этом не знает", 37165),
    ("plot", "Мальчик дружит с психологом и говорит, что видит мёртвых людей", 745),
    ("plot", "Крыса управляет молодым поваром за волосы в парижском ресторане", 2062),
    ("plot", "Девочка работает в бане духов, а её родители превратились в свиней", 129),
    ("noisy", "Кажется, в восьмидесятых был фильм про программиста Нео и две таблетки", 603),
    ("noisy", "Вроде в пятницу герой всё время заново попадает на день сурка", 137),
    ("noisy", "Помню корабль ударился о ледник, героев вроде звали Джон и Роза", 597),
    ("noisy", "Фокусники-соперники, один ездит вроде бы к Эдисону за машиной двойников", 1124),
    ("noisy", "Пацан на машине времени едет к родителям, кажется на красном форде, док ему помогает", 105),
    ("title", "Матрица", 603), ("title", "Титаник", 597), ("title", "Начало", 27205),
    ("title", "Рататуй", 2062), ("title", "Шоу Трумана", 37165),
    ("music", "Javier de Lucas - Tu amor me hace grande", '1504575'),
    ("music", "Tu amor me hace grande - Javier de Lucas", '1504575'),
    ("music_absent", "Песня группы Queen, где Фредди поёт про Галилео и Фигаро", "bohemian rhapsody"),
    ("music_absent", "Песня Майкла Джексона про девушку Билли Джин", "billie jean"),
    ("music_absent", "Та песня Нирваны, в клипе школьный спортзал и черлидеры", "smells like teen spirit"),
    ("unclear", "Тот фильм где человек что-то ищет", None),
    ("unclear", "Песня, там барабан и голос", None),
    ("unclear", "Не помню сюжет, только что смотрел зимой", None),
    ("unclear", "Комедия там смешной момент был", None),
    ("unclear", "Фильм ьззжффъ 999", None),
]


async def main():
    rows = []
    async with ClientSession(timeout=ClientTimeout(total=30)) as session:
        tmdb = TMDB(session, TMDB_URL, TMDB_TOKEN)
        jamendo = Jamendo(session, JAMENDO_URL, str(JAMENDO_ID))
        ai = IntentSearch(session, GEMINI_API_KEY, tmdb, jamendo)
        for group, query, target in CASES:
            row = {"group": group, "query": query, "target": target}
            for mode in ("direct", "ai"):
                start = monotonic()
                try:
                    note = ""
                    if mode == "ai":
                        for attempt in range(2):
                            try:
                                result = await ai.resolve(query)
                                break
                            except GeminiUnavailable as exc:
                                if str(exc) != "Gemini HTTP 429" or attempt:
                                    raise
                                await asyncio.sleep(60)
                        ids = [m["id"] for m in result.movies] + [t.id for t in result.tracks]
                        note = result.note
                        row.update(tokens_in=result.tokens_in, tokens_out=result.tokens_out)
                    elif group.startswith("music") or query.startswith("Песня"):
                        ids = [t.id for t in await search_tracks(jamendo, query)]
                    else:
                        ids = [m["id"] for m in await tmdb.search(query)]
                    row[mode] = {"top3": ids[:3], "note": note}
                except Exception as exc:
                    row[mode] = {"error": str(exc) if isinstance(exc, GeminiUnavailable) else type(exc).__name__}
                row[mode]["seconds"] = round(monotonic() - start, 2)
            rows.append(row)
            Path(__file__).with_name("results.json").write_text(json.dumps(
                {"model": MODEL, "rows": rows}, ensure_ascii=False, indent=2) + "\n")
            print(len(rows), group, row["ai"].get("error", "ok"), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
