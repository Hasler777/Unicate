FROM python:3.11-slim

# ffmpeg нужен для обработки видео
RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Ставим зависимости отдельным слоем — лучше кэшируется
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Копируем код
COPY . .

# Временные файлы пойдут в volume (см. docker-compose)
RUN mkdir -p /app/tmp

CMD ["python", "bot.py"]
