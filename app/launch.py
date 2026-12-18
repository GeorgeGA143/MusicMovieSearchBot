import argparse
import asyncio
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".bot-data"
LOCAL_URL = "http://127.0.0.1:8081"
SELECTION_COLOR = (30, 30, 255)

line = lambda msg, color = "\033[38;2;255;255;255m": print(color + msg)
color = lambda r, g, b: f"\033[38;2;{r};{g};{b}m"
_clear = lambda: (print("\033[38;2;255;255;255m"), os.system("cls" if os.name == "nt" else "clear"))


def ask(header: str, variants: tuple[str, ...] | list[str]):
    index = 0
    corr = []
    max = len(variants)
    def render(index):
        _clear()
        line(header)
        for i, msg in enumerate(variants):
            line(msg, color(*SELECTION_COLOR) if index == i else color(255, 255, 255))
    def _getch():
        if sys.platform == 'win32':
            import msvcrt
            return msvcrt.getwch()
        else:
            import termios
            import tty

            fd = sys.stdin.fileno()
            old_settings = termios.tcgetattr(fd)
        try:
            tty.setraw(sys.stdin.fileno())
            ch = sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        return ch

    render(index)
    while True:
        char = _getch()

        if char == '\x1b' or char == '[' or char == 'A' or char == 'B':
            corr.append(char)

        cl = len(corr)
        if cl == 3 and corr[0] == '\x1b' and corr[1] == '[':
            index = (index + (-1 if corr[2] == 'A' else 1)) % max
            _clear()
            render(index)
        if cl > 2:
            corr = []

        if char in ('\x03', '\x04', ''):
            raise SystemExit("Запуск отменён.")
        if char in ('1', '2'):
            index = int(char) - 1
        if char in ('1', '2', '\r', '\n'):
            _clear()
            return index


def options():
    parser = argparse.ArgumentParser(description="Запуск MMSearchBot")
    parser.add_argument("--mode", choices=("cloud", "local"))
    parser.add_argument(
        "--from-mode", choices=("cloud", "local"),
        help="предыдущий режим при первом запуске после обновления"
    )
    args = parser.parse_args()
    if args.mode is None and sys.stdin.isatty():
        while args.mode is None:
            args.mode = ["cloud", "local"][ask("Выберите режим: ", ("1. Облачный API. ", "2. Локальный API. "))]
    if args.mode is None:
        args.mode = "local" if os.getenv("LOCAL_BOT_API_URL") else "cloud"
    return args


def client(token, mode, local_url):
    if mode == "cloud":
        return Bot(token)
    return Bot(token, session=AiohttpSession(api=TelegramAPIServer.from_base(local_url)))


async def listening(host, port):
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 1)
    except (OSError, TimeoutError):
        return False
    writer.close()
    await writer.wait_closed()
    return True


@asynccontextmanager
async def local_server(needed, url):
    child = None
    try:
        if needed:
            endpoint = urlsplit(url)
            if endpoint.scheme != "http" or endpoint.hostname not in ("127.0.0.1", "localhost", "::1"):
                raise SystemExit("Для локального API укажите HTTP-адрес loopback.")
            port = endpoint.port or 80
            if not await listening(endpoint.hostname, port):
                binary = ROOT / "telegram-bot-api/build/telegram-bot-api"
                if not os.access(binary, os.X_OK):
                    raise SystemExit(f"Сначала соберите локальный сервер: {binary}")
                directory = Path.home() / ".local/share/telegram-bot-api"
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                env = os.environ.copy()
                if not all(env.get(k) for k in ("TELEGRAM_API_ID", "TELEGRAM_API_HASH")):
                    raise SystemExit("Заполните TELEGRAM_API_ID и TELEGRAM_API_HASH в .env.")
                child = await asyncio.create_subprocess_exec(str(binary), "--local",
                    f"--http-ip-address={endpoint.hostname}", f"--http-port={port}", f"--dir={directory}", env=env)
                for _ in range(100):
                    if child.returncode is not None:
                        raise SystemExit("Локальный Bot API завершился при запуске.")
                    if await listening(endpoint.hostname, port):
                        break
                    await asyncio.sleep(0.2)
                else:
                    raise SystemExit("Локальный Bot API не открыл порт.")
        yield
    finally:
        if child is not None and child.returncode is None:
            child.terminate()
            await child.wait()


@asynccontextmanager
async def connected_bot(token, args):
    marker = DATA / f"{token.split(':')[0]}.mode"
    previous = marker.read_text().strip() if marker.exists() else args.from_mode
    if previous is None and sys.stdin.isatty():
        answer = ask("Где бот работал до обновления?", ("1. Облако / Новый бот. ", "2. Локально. "))
        previous = "local" if answer == 1 else "cloud"
    previous = previous or "cloud"
    if previous not in ("local", "cloud"):
        raise SystemExit("Некорректная запись предыдущего режима.")
    url = os.getenv("LOCAL_BOT_API_URL") or LOCAL_URL
    async with local_server(args.mode == "local", url):
        if previous != args.mode:
            async with local_server(previous == "local", url), client(token, previous, url) as old:
                if not await old.log_out():
                    raise SystemExit("Telegram не подтвердил выход.")
        # After logout, retries must continue on the destination even if login is delayed.
        temp = marker.with_suffix(".tmp")
        temp.write_text(args.mode)
        temp.replace(marker)
        async with client(token, args.mode, url) as bot:
            yield bot
