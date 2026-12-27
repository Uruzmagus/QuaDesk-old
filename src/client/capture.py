# -*- coding: utf-8 -*-
"""
Захват экрана. Один поток на монитор, сколько бы зрителей ни подключилось.
Основной способ - DXGI Desktop Duplication (видеокарта), запасной - GDI (mss):
Windows 7, повёрнутый экран, виртуальная машина без видеодрайвера.
"""

from __future__ import annotations

import ctypes
import threading
import time
from typing import Optional

import mss

from src.common.lang import tr
from src.client.desktop import DesktopFollower

try:
    import comtypes
    import numpy as np
    from dxcam._libs.d3d11 import ID3D11Texture2D
    from dxcam._libs.dxgi import DXGI_OUTDUPL_FRAME_INFO, IDXGIResource
    from dxcam.core.device import Device
    from dxcam.core.dxgi_duplicator import DXGIDuplicator
    from dxcam.core.output import Output
    from dxcam.core.stagesurf import StageSurface
    from dxcam.util.io import enum_dxgi_adapters
    HAVE_DXGI = True
except Exception:  # на Windows 7 этих библиотек нет
    HAVE_DXGI = False

WAIT_TIMEOUT = 0x887A0027


class Frame:
    """Кадр BGRA. data - буфер width*height*4 байт без выравнивания строк."""

    __slots__ = ("data", "width", "height", "seq", "stamp")

    def __init__(self, data, width, height, seq):
        self.data, self.width, self.height, self.seq = data, width, height, seq
        self.stamp = time.perf_counter()


def list_monitors() -> list:
    with mss.mss() as sct:
        return [dict(m) for m in (sct.monitors[1:] or sct.monitors[:1])]


class _GdiGrabber:
    name = "GDI"

    def __init__(self, mon: dict):
        self.mon = mon
        self.sct = mss.mss()
        self.prev = None

    def grab(self, timeout: float):
        shot = self.sct.grab(self.mon)
        raw = bytes(shot.bgra) if not isinstance(shot.bgra, bytes) else shot.bgra
        if raw == self.prev:
            time.sleep(min(timeout, 0.03))
            return None
        self.prev = raw
        return raw, shot.size[0], shot.size[1]

    def close(self):
        self.sct.close()


class _DxgiGrabber:
    name = "DXGI"

    def __init__(self, mon: dict):
        self.dup = self.stage = None
        want = (mon["left"], mon["top"], mon["left"] + mon["width"], mon["top"] + mon["height"])
        for adapter in enum_dxgi_adapters():
            device = Device(adapter)
            for raw in device.enum_outputs():
                out = Output(raw)
                r = out.desc.DesktopCoordinates
                if out.attached_to_desktop and (r.left, r.top, r.right, r.bottom) == want:
                    if out.rotation_angle:
                        raise RuntimeError(tr("повёрнутый экран"))
                    self.device = device
                    self.dup = DXGIDuplicator(output=out, device=device)
                    self.stage = StageSurface(output=out, device=device)
                    self.w, self.h = out.surface_size
                    return
        raise RuntimeError(tr("монитор не найден в DXGI"))

    def grab(self, timeout: float):
        info = DXGI_OUTDUPL_FRAME_INFO()
        res = ctypes.POINTER(IDXGIResource)()
        dup = self.dup.duplicator
        try:
            dup.AcquireNextFrame(int(timeout * 1000), ctypes.byref(info), ctypes.byref(res))
        except comtypes.COMError as e:
            if e.hresult & 0xFFFFFFFF == WAIT_TIMEOUT:
                return None
            raise
        try:
            if not int(info.LastPresentTime):
                return None  # сдвинулся только курсор
            texture = res.QueryInterface(ID3D11Texture2D)
            self.device.im_context.CopyResource(self.stage.texture, texture)
        finally:
            dup.ReleaseFrame()
        rect = self.stage.map()
        try:
            src = np.ctypeslib.as_array(rect.pBits, shape=(self.h, rect.Pitch))
            data = src[:, :self.w * 4].copy()
        finally:
            self.stage.unmap()
        return data.reshape(self.h, self.w, 4), self.w, self.h

    def close(self):
        # release() из dxcam вызывает Release(), а comtypes потом делает это ещё раз и портит память.
        # Достаточно убрать ссылки: счётчик COM уменьшится ровно один раз
        self.dup = self.stage = self.device = None


class ScreenSource:
    """Поток захвата одного монитора. wait_frame() отдаёт только новые кадры."""

    def __init__(self, index: int, follow_desktop: bool, log):
        self.index = index
        self.users = 0
        self.mon = None
        self.count = 1
        self.backend = ""
        self.max_fps = 60
        self._follow = follow_desktop
        self._log = log
        self._cond = threading.Condition()
        self._frame: Optional[Frame] = None
        self._running = True
        threading.Thread(target=self._run, daemon=True, name="capture").start()

    def stop(self):
        self._running = False
        with self._cond:
            self._cond.notify_all()

    def wait_frame(self, after_seq: int, timeout: float) -> Optional[Frame]:
        with self._cond:
            self._cond.wait_for(
                lambda: not self._running or (self._frame is not None and self._frame.seq > after_seq), timeout)
            frame = self._frame
        return frame if frame is not None and frame.seq > after_seq else None

    def latest(self) -> Optional[Frame]:
        return self._frame

    def _open(self):
        monitors = list_monitors()
        self.count = len(monitors)
        self.mon = monitors[min(max(1, self.index), len(monitors)) - 1]
        if HAVE_DXGI:
            try:
                return _DxgiGrabber(self.mon)
            except Exception as e:
                reason = e
        else:
            reason = tr("DXGI недоступен")
        grabber = _GdiGrabber(self.mon)
        if self.backend != grabber.name:
            self._log(tr("Захват экрана через GDI (%s)") % reason)
        return grabber

    def _run(self):
        follower = DesktopFollower(self._follow)
        grabber = None
        seq = 0
        next_check = 0.0
        seed_at = None      # когда снять экран через GDI, если видеокарта молчит
        while self._running:
            t0 = time.perf_counter()
            try:
                if t0 >= next_check:
                    next_check = t0 + (0.25 if self._follow else 1.5)
                    moved = follower.follow()
                    changed = grabber is not None and self._layout_changed()
                    if grabber is not None and (moved or changed):
                        grabber.close()
                        grabber = None
                if grabber is None:
                    grabber = self._open()
                    self.backend = grabber.name
                    seed_at = t0 + 0.2 if grabber.name != "GDI" else None
                got = grabber.grab(0.1)
                if got is not None:
                    seed_at = None
                elif seed_at is not None and time.perf_counter() >= seed_at:
                    # Экран неподвижен или монитор спит: DXGI не даёт даже первого кадра
                    seed_at = time.perf_counter() + 1.0
                    got = self._snapshot()
                if got is None:
                    continue
                seq += 1
                with self._cond:
                    self._frame = Frame(got[0], got[1], got[2], seq)
                    self._cond.notify_all()
                rest = 1.0 / self.max_fps - (time.perf_counter() - t0) - 0.001
                if rest > 0:
                    time.sleep(rest)
            except Exception:
                # Смена разрешения, блокировка экрана, полноэкранная игра: открываем захват заново
                if grabber is not None:
                    grabber.close()
                    grabber = None
                time.sleep(0.15)
        if grabber is not None:
            grabber.close()

    def _snapshot(self):
        gdi = _GdiGrabber(self.mon)
        try:
            got = gdi.grab(0)
        finally:
            gdi.close()
        old = self._frame
        if old is not None and isinstance(old.data, bytes) and old.data == got[0]:
            return None
        return got

    def _layout_changed(self) -> bool:
        metric = ctypes.windll.user32.GetSystemMetrics
        now = tuple(metric(i) for i in (76, 77, 78, 79, 80))
        old, self._layout = getattr(self, "_layout", now), now
        return old != now


class CaptureHub:
    def __init__(self, follow_desktop: bool, log):
        self._follow = follow_desktop
        self._log = log
        self._sources: dict = {}
        self._lock = threading.Lock()

    def acquire(self, index: int) -> ScreenSource:
        with self._lock:
            src = self._sources.get(index)
            if src is None:
                src = self._sources[index] = ScreenSource(index, self._follow, self._log)
            src.users += 1
            return src

    def release(self, src: ScreenSource) -> None:
        with self._lock:
            src.users -= 1
            if src.users <= 0:
                src.stop()
                if self._sources.get(src.index) is src:
                    del self._sources[src.index]
