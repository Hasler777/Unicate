"""Ядро уникализации: собирает ffmpeg-команду из параметров пресета."""
import asyncio
import os
import random
import uuid
from dataclasses import dataclass

from config import Preset, TMP_DIR


@dataclass
class Params:
    """Конкретные значения параметров, выбранные из диапазонов пресета."""
    crop_px: int
    zoom: float
    rotate_deg: float
    speed: float
    brightness: float
    contrast: float
    saturation: float
    hue_deg: float
    noise: int
    fps_delta: float
    pitch: float
    tempo: float
    flip_horizontal: bool

    @classmethod
    def from_preset(cls, p: Preset) -> "Params":
        rnd_f = lambda rng: random.uniform(*rng)
        rnd_i = lambda rng: random.randint(int(rng[0]), int(rng[1]))
        return cls(
            crop_px=rnd_i(p.crop_px),
            zoom=rnd_f(p.zoom),
            rotate_deg=rnd_f(p.rotate_deg),
            speed=rnd_f(p.speed),
            brightness=rnd_f(p.brightness),
            contrast=rnd_f(p.contrast),
            saturation=rnd_f(p.saturation),
            hue_deg=rnd_f(p.hue_deg),
            noise=rnd_i(p.noise),
            fps_delta=rnd_f(p.fps_delta),
            pitch=rnd_f(p.pitch),
            tempo=rnd_f(p.tempo),
            flip_horizontal=p.flip_horizontal,
        )


def _build_video_filter(prm: Params) -> str:
    """Составляет строку -vf для ffmpeg."""
    parts = []

    # Кроп краёв: отрезаем по N пикселей с каждой стороны
    c = prm.crop_px
    parts.append(f"crop=iw-{2*c}:ih-{2*c}:{c}:{c}")

    # Zoom через scale с сохранением исходных пропорций,
    # потом crop до исходного размера
    zoom_pct = int(prm.zoom * 1000) / 1000  # округление
    parts.append(f"scale=iw*{zoom_pct}:ih*{zoom_pct}")
    parts.append("crop=iw/{0}:ih/{0}".format(zoom_pct))

    # Микроповорот
    if abs(prm.rotate_deg) > 0.05:
        rad = prm.rotate_deg * 3.14159265 / 180
        parts.append(f"rotate={rad:.5f}:ow=iw:oh=ih:fillcolor=black")

    # Зеркало
    if prm.flip_horizontal:
        parts.append("hflip")

    # Цветокоррекция
    parts.append(
        f"eq=brightness={prm.brightness:.3f}:"
        f"contrast={prm.contrast:.3f}:"
        f"saturation={prm.saturation:.3f}"
    )

    # Hue shift
    if abs(prm.hue_deg) > 0.1:
        parts.append(f"hue=h={prm.hue_deg:.2f}")

    # Шум
    if prm.noise > 0:
        parts.append(f"noise=alls={prm.noise}:allf=t")

    # Скорость видео (setpts — обратная, поэтому делим)
    if abs(prm.speed - 1.0) > 0.001:
        parts.append(f"setpts={1/prm.speed:.5f}*PTS")

    return ",".join(parts)


def _build_audio_filter(prm: Params) -> str:
    """Составляет строку -af для ffmpeg."""
    parts = []

    # Изменение скорости видео должно соответствовать аудио,
    # но с дополнительной вариацией темпа/pitch
    total_tempo = prm.speed * prm.tempo
    # asetrate меняет pitch, aresample возвращает стандартную частоту
    # atempo работает в диапазоне 0.5–2.0
    parts.append(f"asetrate=44100*{prm.pitch:.5f}")
    parts.append("aresample=44100")
    parts.append(f"atempo={total_tempo:.5f}")

    return ",".join(parts)


async def process_video(
    input_path: str,
    preset: Preset,
    output_dir: str = TMP_DIR,
) -> tuple[str, Params]:
    """
    Обрабатывает видео по заданному пресету.
    Возвращает путь к результату и реально использованные параметры.
    """
    prm = Params.from_preset(preset)
    output_path = os.path.join(output_dir, f"out_{uuid.uuid4().hex}.mp4")

    vf = _build_video_filter(prm)
    af = _build_audio_filter(prm)

    # Целевой FPS — со сдвигом от 30
    target_fps = 30 + prm.fps_delta

    cmd = [
        "ffmpeg", "-y",
        "-i", input_path,
        "-vf", vf,
        "-af", af,
        "-r", f"{target_fps:.3f}",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23",
        "-c:a", "aac",
        "-b:a", "128k",
        # Очистка и подмена метаданных
        "-map_metadata", "-1",
        "-metadata", f"encoder=lavf{random.randint(58,61)}.{random.randint(0,99)}.{random.randint(0,99)}",
        "-metadata", f"title=",
        "-metadata", f"comment={uuid.uuid4().hex[:8]}",
        "-movflags", "+faststart",
        output_path,
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        err = stderr.decode(errors="ignore")[-500:]
        raise RuntimeError(f"ffmpeg failed: {err}")

    return output_path, prm
