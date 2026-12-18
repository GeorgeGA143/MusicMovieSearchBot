import asyncio

from aiogram import Bot

from app.config import BOT_TOKEN


async def migrate():
    async with Bot(BOT_TOKEN) as bot:
        print(await bot.log_out())

if __name__ == "__main__":
    asyncio.run(migrate())
