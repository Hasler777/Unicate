"""Конфигурация бота и пресетов уникализации."""
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# Whitelist Telegram user IDs, разделённые запятыми. Пустая строка = доступ закрыт.
# Пример: ALLOWED_USER_IDS=123456789,987654321
_raw_ids = os.getenv("ALLOWED_USER_IDS", "").strip()
ALLOWED_USER_IDS: set = {
    int(x.strip()) for x in _raw_ids.split(",") if x.strip().isdigit()
} if _raw_ids else set()

# Telegram ID администратора (получает уведомления о попытках доступа).
ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", "0") or 0)

# Папки
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TMP_DIR = os.path.join(BASE_DIR, "tmp")
os.makedirs(TMP_DIR, exist_ok=True)

# Лимиты
MAX_FILE_SIZE_MB = 50           # Telegram Bot API лимит
MAX_DURATION_SEC = 180          # до 3 минут


@dataclass
class Preset:
    """Пресет уникализации. Все значения — диапазоны (min, max) для рандомизации."""
    name: str
    # Видео
    crop_px: tuple            # обрезка краёв в пикселях
    zoom: tuple               # масштаб (1.01 = +1%)
    rotate_deg: tuple         # поворот в градусах
    speed: tuple              # скорость видео
    brightness: tuple         # яркость (-1..1, реально ±0.05)
    contrast: tuple           # контраст (1 = без изменений)
    saturation: tuple         # насыщенность
    hue_deg: tuple            # сдвиг оттенка
    noise: tuple              # уровень шума (0..100)
    fps_delta: tuple          # сдвиг FPS
    # Аудио
    pitch: tuple              # сдвиг pitch в процентах (1.01 = +1%)
    tempo: tuple              # темп аудио
    # Дополнительно
    flip_horizontal: bool     # зеркало по горизонтали


PRESETS = {
    "light": Preset(
        name="Лёгкий",
        crop_px=(1, 2),
        zoom=(1.010, 1.015),
        rotate_deg=(-0.3, 0.3),
        speed=(0.99, 1.01),
        brightness=(-0.02, 0.02),
        contrast=(0.98, 1.02),
        saturation=(0.97, 1.03),
        hue_deg=(-1, 1),
        noise=(1, 3),
        fps_delta=(-0.1, 0.1),
        pitch=(0.99, 1.01),
        tempo=(0.99, 1.01),
        flip_horizontal=False,
    ),
    "medium": Preset(
        name="Средний",
        crop_px=(2, 4),
        zoom=(1.015, 1.025),
        rotate_deg=(-0.5, 0.5),
        speed=(0.98, 1.02),
        brightness=(-0.03, 0.03),
        contrast=(0.96, 1.04),
        saturation=(0.95, 1.05),
        hue_deg=(-2, 2),
        noise=(2, 5),
        fps_delta=(-0.15, 0.15),
        pitch=(0.985, 1.015),
        tempo=(0.98, 1.02),
        flip_horizontal=False,
    ),
    "hard": Preset(
        name="Жёсткий",
        crop_px=(3, 5),
        zoom=(1.020, 1.030),
        rotate_deg=(-0.8, 0.8),
        speed=(0.97, 1.03),
        brightness=(-0.04, 0.04),
        contrast=(0.95, 1.05),
        saturation=(0.93, 1.07),
        hue_deg=(-2.5, 2.5),
        noise=(3, 7),
        fps_delta=(-0.2, 0.2),
        pitch=(0.98, 1.02),
        tempo=(0.97, 1.03),
        flip_horizontal=False,  # включай только если уверен, что в кадре нет текста
    ),
}

DEFAULT_PRESET = "medium"
