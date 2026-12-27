# -*- coding: utf-8 -*-
"""Кодирование кадров: H.264 (NVENC / MediaFoundation / QSV / AMF / x264) и JPEG для старых и веб-клиентов."""

from __future__ import annotations

from src.common.lang import tr
import io
import threading
from typing import Optional

from PIL import Image, ImageChops

try:
    import av
    import numpy as np
    from fractions import Fraction
    HAVE_H264 = True
except Exception:
    HAVE_H264 = False

_NVENC = {"preset": "p2", "tune": "ull", "rc": "vbr", "zerolatency": "1", "delay": "0", "forced-idr": "1"}
_CANDIDATES = [
    ("h264_nvenc", "bgra", _NVENC),
    ("h264_qsv", "nv12", {"preset": "veryfast", "async_depth": "1", "forced_idr": "1", "low_power": "0"}),
    ("h264_amf", "nv12", {"usage": "ultralowlatency", "quality": "speed", "forced_idr": "1"}),
    ("h264_mf", "nv12", {"hw_encoding": "1", "scenario": "display_remoting"}),
    ("libx264", "yuv420p", {"preset": "ultrafast", "tune": "zerolatency", "forced-idr": "1"}),
]
_best: Optional[tuple] = None
_best_lock = threading.Lock()


def _open_codec(candidate, w, h, fps, bitrate):
    name, fmt, options = candidate
    ctx = av.CodecContext.create(name, "w")
    ctx.width, ctx.height, ctx.pix_fmt = w, h, fmt
    ctx.time_base = Fraction(1, 1000)
    ctx.framerate = Fraction(fps, 1)
    ctx.bit_rate = bitrate
    ctx.gop_size = 100000
    ctx.max_b_frames = 0
    opts = dict(options)
    # Ограничиваем всплески, чтобы ключевой кадр не создавал очередь в сети
    opts["maxrate"] = str(int(bitrate * 1.5))
    opts["bufsize"] = str(int(bitrate * 0.5))
    if name == "libx264":
        opts["threads"] = "4"
    ctx.options = opts
    return ctx


def pick_encoder() -> Optional[tuple]:
    """Находит кодировщик, который на этом ПК выдаёт кадр сразу, без задержки."""
    global _best, HAVE_H264
    if not HAVE_H264:
        return None
    with _best_lock:
        if _best is None:
            for cand in _CANDIDATES:
                try:
                    ctx = _open_codec(cand, 640, 480, 30, 2_000_000)
                    got = 0
                    for i in range(3):
                        frame = av.VideoFrame(640, 480, cand[1])
                        frame.pts = i * 33
                        got += bool(ctx.encode(frame))
                    if got >= 2:
                        _best = cand
                        break
                except Exception:
                    continue
            if _best is None:
                HAVE_H264 = False
        return _best


class H264Encoder:
    """Пересоздаётся при смене размера; битрейт меняется с новым ключевым кадром."""

    def __init__(self, src_w, src_h, max_width, fps, bitrate):
        self.src = (src_w, src_h)
        scale = min(1.0, max_width / float(src_w)) if max_width else 1.0
        self.width = max(2, int(src_w * scale) // 2 * 2)
        self.height = max(2, int(src_h * scale) // 2 * 2)
        self.fps, self.bitrate = fps, bitrate
        cand = pick_encoder()
        if cand is None:
            raise RuntimeError(tr("H.264 недоступен"))
        self.name, self.fmt = cand[0], cand[1]
        self.ctx = _open_codec(cand, self.width, self.height, fps, bitrate)
        self._pts = -1

    def encode(self, frame, stamp_ms: int, keyframe: bool):
        arr = frame.data
        if not isinstance(arr, np.ndarray):
            arr = np.frombuffer(arr, np.uint8).reshape(frame.height, frame.width, 4)
        pic = av.VideoFrame.from_ndarray(arr, format="bgra")
        if self.fmt != "bgra" or (self.width, self.height) != (frame.width, frame.height):
            pic = pic.reformat(self.width, self.height, self.fmt,
                               interpolation="FAST_BILINEAR" if self.width == frame.width else "AREA")
        self._pts = max(self._pts + 1, stamp_ms)
        pic.pts = self._pts
        if keyframe:
            pic.pict_type = av.video.frame.PictureType.I
        packets = self.ctx.encode(pic)
        return b"".join(bytes(p) for p in packets), any(p.is_keyframe for p in packets)


class JpegEncoder:
    """Отправляет только изменившуюся область, выровненную по сетке 16 пикселей."""

    def __init__(self):
        self.prev = None

    def encode(self, frame, max_width, quality, keyframe, cursor=None):
        """Возвращает (jpeg, x, y, ширина, высота, ключевой) или None, если ничего не изменилось."""
        img = Image.frombuffer("RGB", (frame.width, frame.height), frame.data, "raw", "BGRX", 0, 1)
        if cursor is not None:
            img = draw_cursor(img.copy(), cursor)
        if max_width and img.width > max_width:
            size = (max_width, max(1, img.height * max_width // img.width))
            img = img.resize(size, Image.BILINEAR, reducing_gap=2.0)
        box = None
        if not keyframe and self.prev is not None and self.prev.size == img.size:
            box = ImageChops.difference(img, self.prev).getbbox()
            if box is None:
                return None
            box = (box[0] // 16 * 16, box[1] // 16 * 16,
                   min(img.width, (box[2] + 15) // 16 * 16), min(img.height, (box[3] + 15) // 16 * 16))
            if (box[2] - box[0]) * (box[3] - box[1]) > 0.6 * img.width * img.height:
                box = None
        self.prev = img
        part = img if box is None else img.crop(box)
        buf = io.BytesIO()
        part.save(buf, "JPEG", quality=int(quality))
        x, y = (0, 0) if box is None else box[:2]
        return buf.getvalue(), x, y, img.width, img.height, box is None


def draw_cursor(img, pos):
    from PIL import ImageDraw
    x, y = pos
    if 0 <= x < img.width and 0 <= y < img.height:
        shape = ((0, 0), (0, 18), (4, 14), (9, 22), (12, 21), (7, 13), (13, 13))
        ImageDraw.Draw(img).polygon([(x + a, y + b) for a, b in shape],
                                    fill=(255, 255, 255), outline=(0, 0, 0))
    return img
