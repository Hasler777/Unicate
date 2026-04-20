"""Анализ двух видео: сравнение хэшей, метаданных, pHash кадров, аудио."""
import asyncio
import hashlib
import json
import os
import tempfile
import uuid
from dataclasses import dataclass

import imagehash
from PIL import Image


# -------- Хэши --------

def file_md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# -------- ffprobe / ffmpeg --------

async def _run(cmd: list[str]) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await proc.communicate()
    return proc.returncode, out, err


async def ffprobe_info(path: str) -> dict:
    """Возвращает json с потоками и форматом."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_streams", "-show_format",
        "-print_format", "json",
        path,
    ]
    rc, out, _ = await _run(cmd)
    if rc != 0:
        return {}
    try:
        return json.loads(out.decode())
    except Exception:
        return {}


def _video_stream(info: dict) -> dict:
    for s in info.get("streams", []):
        if s.get("codec_type") == "video":
            return s
    return {}


def _audio_stream(info: dict) -> dict:
    for s in info.get("streams", []):
        if s.get("codec_type") == "audio":
            return s
    return {}


def _format_tags(info: dict) -> dict:
    return (info.get("format", {}) or {}).get("tags", {}) or {}


# -------- pHash кадров --------

async def extract_frames(video_path: str, n: int = 5, out_dir: str = None) -> list[str]:
    """Равномерно извлекает n кадров из видео. Возвращает список путей."""
    out_dir = out_dir or tempfile.mkdtemp(prefix="frames_")
    # Длительность
    info = await ffprobe_info(video_path)
    duration = float((info.get("format") or {}).get("duration", 0) or 0)
    if duration <= 0:
        duration = 1.0

    paths = []
    # Берём кадры в моменты 10%, 30%, 50%, 70%, 90% длительности
    ratios = [(i + 1) / (n + 1) for i in range(n)]
    for i, r in enumerate(ratios):
        ts = duration * r
        frame_path = os.path.join(out_dir, f"f{i}.jpg")
        cmd = [
            "ffmpeg", "-y", "-ss", f"{ts:.3f}", "-i", video_path,
            "-vframes", "1", "-q:v", "3", frame_path,
        ]
        rc, _, _ = await _run(cmd)
        if rc == 0 and os.path.exists(frame_path):
            paths.append(frame_path)
    return paths


def compute_phash(image_path: str) -> imagehash.ImageHash:
    return imagehash.phash(Image.open(image_path), hash_size=16)


async def compare_phash(video_a: str, video_b: str, n: int = 5) -> dict:
    """Извлекает кадры и считает среднее расстояние Хэмминга между pHash."""
    a_dir = tempfile.mkdtemp(prefix="phash_a_")
    b_dir = tempfile.mkdtemp(prefix="phash_b_")
    try:
        frames_a = await extract_frames(video_a, n=n, out_dir=a_dir)
        frames_b = await extract_frames(video_b, n=n, out_dir=b_dir)

        pairs = min(len(frames_a), len(frames_b))
        if pairs == 0:
            return {"distance": None, "pairs": 0}

        distances = []
        for i in range(pairs):
            ha = compute_phash(frames_a[i])
            hb = compute_phash(frames_b[i])
            distances.append(ha - hb)

        avg = sum(distances) / len(distances)
        return {
            "distance": avg,
            "max": max(distances),
            "min": min(distances),
            "pairs": pairs,
            "hash_bits": 256,  # hash_size=16 → 16*16 = 256 бит
        }
    finally:
        for d in (a_dir, b_dir):
            try:
                for f in os.listdir(d):
                    os.remove(os.path.join(d, f))
                os.rmdir(d)
            except Exception:
                pass


# -------- Аудио-сравнение --------

async def audio_md5(video_path: str) -> str:
    """MD5 декодированного аудио-потока. Отлично ловит pitch/tempo-сдвиги."""
    tmp_wav = os.path.join(tempfile.gettempdir(), f"aud_{uuid.uuid4().hex}.wav")
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-vn", "-ac", "1", "-ar", "22050", "-f", "wav",
        tmp_wav,
    ]
    rc, _, _ = await _run(cmd)
    if rc != 0 or not os.path.exists(tmp_wav):
        return ""
    try:
        return file_md5(tmp_wav)
    finally:
        try:
            os.remove(tmp_wav)
        except Exception:
            pass


# -------- Отчёт --------

@dataclass
class CompareReport:
    md5_a: str
    md5_b: str
    meta_a: dict
    meta_b: dict
    phash: dict
    audio_a: str
    audio_b: str

    def render(self) -> str:
        lines = ["<b>📊 Анализ уникализации</b>", ""]

        # Файловые хэши
        same_md5 = self.md5_a == self.md5_b
        lines.append("🔹 <b>Хэши файлов (MD5)</b>")
        lines.append(f"   A: <code>{self.md5_a[:16]}…</code>")
        lines.append(f"   B: <code>{self.md5_b[:16]}…</code>")
        lines.append("   ❌ Одинаковые — файл не изменён" if same_md5 else "   ✅ Различны")
        lines.append("")

        # Параметры видео
        va, vb = _video_stream(self.meta_a), _video_stream(self.meta_b)
        fa, fb = self.meta_a.get("format", {}), self.meta_b.get("format", {})
        lines.append("🔹 <b>Параметры</b>")
        lines.append(f"   Разрешение:  {va.get('width')}x{va.get('height')}  →  {vb.get('width')}x{vb.get('height')}")
        lines.append(f"   Длительность: {float(fa.get('duration', 0)):.2f}с  →  {float(fb.get('duration', 0)):.2f}с")
        lines.append(f"   FPS:          {va.get('r_frame_rate', '?')}  →  {vb.get('r_frame_rate', '?')}")
        lines.append(f"   Битрейт:      {int(fa.get('bit_rate', 0))//1000} kbps  →  {int(fb.get('bit_rate', 0))//1000} kbps")
        lines.append("")

        # Метаданные
        ta = _format_tags(self.meta_a)
        tb = _format_tags(self.meta_b)
        enc_a = ta.get("encoder", "—")
        enc_b = tb.get("encoder", "—")
        date_a = ta.get("creation_time", "—")
        date_b = tb.get("creation_time", "—")
        lines.append("🔹 <b>Метаданные</b>")
        lines.append(f"   encoder:       {enc_a}  →  {enc_b}")
        lines.append(f"   creation_time: {date_a}  →  {date_b}")
        cleaned = enc_a != enc_b or date_a != date_b
        lines.append("   ✅ Изменены" if cleaned else "   ⚠️ Не изменились")
        lines.append("")

        # pHash
        ph = self.phash
        lines.append("🔹 <b>Перцептивный хэш кадров (pHash)</b>")
        if ph.get("distance") is None:
            lines.append("   ⚠️ Не удалось сравнить кадры")
        else:
            d = ph["distance"]
            bits = ph["hash_bits"]
            lines.append(f"   Среднее расстояние: <b>{d:.1f}</b> из {bits} бит (по {ph['pairs']} парам)")
            if d <= 5:
                lines.append("   ❌ Платформа посчитает ДУБЛИКАТОМ")
            elif d <= 15:
                lines.append("   ⚠️ Пограничная зона — может сработать защита")
            else:
                lines.append("   ✅ Платформа НЕ посчитает дубликатом")
        lines.append("")

        # Аудио
        lines.append("🔹 <b>Аудио-отпечаток</b>")
        if not self.audio_a or not self.audio_b:
            lines.append("   ⚠️ Нет аудио или не удалось извлечь")
        else:
            same_audio = self.audio_a == self.audio_b
            lines.append(f"   A: <code>{self.audio_a[:12]}…</code>")
            lines.append(f"   B: <code>{self.audio_b[:12]}…</code>")
            lines.append("   ❌ Идентичны — аудио не менялось" if same_audio else "   ✅ Различны")
        lines.append("")

        # Вердикт
        verdict_ok = (
            not same_md5
            and cleaned
            and (ph.get("distance") is None or ph["distance"] > 5)
        )
        lines.append("━" * 20)
        lines.append("<b>ВЕРДИКТ:</b> ✅ Уникализировано успешно" if verdict_ok
                     else "<b>ВЕРДИКТ:</b> ⚠️ Уникализация слабая / не сработала")
        return "\n".join(lines)


async def compare_videos(path_a: str, path_b: str) -> CompareReport:
    """Полный анализ двух видео. Выполняет задачи параллельно."""
    md5_a_t = asyncio.to_thread(file_md5, path_a)
    md5_b_t = asyncio.to_thread(file_md5, path_b)
    meta_a_t = ffprobe_info(path_a)
    meta_b_t = ffprobe_info(path_b)
    phash_t = compare_phash(path_a, path_b, n=5)
    aud_a_t = audio_md5(path_a)
    aud_b_t = audio_md5(path_b)

    md5_a, md5_b, meta_a, meta_b, phash, aud_a, aud_b = await asyncio.gather(
        md5_a_t, md5_b_t, meta_a_t, meta_b_t, phash_t, aud_a_t, aud_b_t
    )
    return CompareReport(md5_a, md5_b, meta_a, meta_b, phash, aud_a, aud_b)
