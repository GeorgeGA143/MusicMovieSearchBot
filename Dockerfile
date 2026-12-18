FROM python:3.14-slim-trixie AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/home/bot
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin bot \
    && install -d -m 700 -o bot -g bot /app/.bot-data /home/bot/.local/share/telegram-bot-api

COPY main.py .
COPY app/ app/
USER bot
ENTRYPOINT ["python", "main.py"]

# BuildKit skips this stage for the default cloud image.
FROM debian:trixie-slim AS api-build
ARG API_REVISION=5df614c91dab8662cfbb24a501ec89949fdcfebb
ARG BUILD_JOBS=2
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git cmake g++ make gperf libssl-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git init -q && git remote add origin https://github.com/tdlib/telegram-bot-api.git \
    && git fetch --depth=1 origin "$API_REVISION" && git checkout --detach FETCH_HEAD \
    && git submodule update --init --recursive --depth=1
RUN cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
    && cmake --build build --target telegram-bot-api --parallel "$BUILD_JOBS" \
    && strip build/telegram-bot-api

FROM runtime AS local
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=api-build /src/build/telegram-bot-api /app/telegram-bot-api/build/telegram-bot-api
USER bot
RUN /app/telegram-bot-api/build/telegram-bot-api --version
CMD ["--mode", "local"]

FROM runtime AS cloud
CMD ["--mode", "cloud"]
