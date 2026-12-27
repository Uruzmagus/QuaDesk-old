# -*- coding: utf-8 -*-
"""Звук удалённого ПК: WASAPI loopback -> Opus. Один захват на всех слушателей."""

from __future__ import annotations

from src.common.lang import tr
import threading
import time

try:
    import av
    import numpy as np
    import pyaudiowpatch as pyaudio
    HAVE_AUDIO = True
except Exception:
    HAVE_AUDIO = False

RATE = 48000
BLOCK = 960  # 20 мс


class AudioHub:
    def __init__(self, log):
        self._log = log
        self._listeners: dict = {}
        self._lock = threading.Lock()
        self._running = False

    def add(self, key, callback) -> bool:
        """callback(opus_bytes) вызывается 50 раз в секунду, пока на ПК что-то звучит."""
        if not HAVE_AUDIO:
            return False
        with self._lock:
            self._listeners[key] = callback
            if not self._running:
                self._running = True
                threading.Thread(target=self._run, daemon=True, name="audio").start()
        return True

    def remove(self, key) -> None:
        with self._lock:
            self._listeners.pop(key, None)

    def _alive(self) -> bool:
        with self._lock:
            if not self._listeners:
                self._running = False
            return self._running

    def _run(self):
        failed = False
        while self._alive():
            try:
                self._capture()
                failed = False
            except Exception as e:
                if not failed:
                    self._log(tr("Звук недоступен: %s") % e)
                failed = True
                time.sleep(3)

    def _capture(self):
        """Работает до смены устройства вывода, отключения слушателей или ошибки."""
        pa = pyaudio.PyAudio()
        stream = None
        try:
            dev = pa.get_default_wasapi_loopback()
            rate, channels = int(dev["defaultSampleRate"]), max(1, int(dev["maxInputChannels"]))
            encoder = av.CodecContext.create("libopus", "w")
            encoder.sample_rate, encoder.layout, encoder.format = RATE, "stereo", "s16"
            encoder.bit_rate = 128000
            encoder.options = {"application": "lowdelay", "frame_duration": "20"}
            resampler = av.AudioResampler("s16", "stereo", RATE, BLOCK)
            chunk = rate // 50
            stream = pa.open(format=pyaudio.paInt16, channels=channels, rate=rate, input=True,
                             input_device_index=dev["index"], frames_per_buffer=chunk)
            check_at = time.monotonic() + 5
            while self._alive():
                if time.monotonic() > check_at:
                    check_at = time.monotonic() + 5
                    if not stream.is_active():
                        return
                # При тишине loopback не присылает данных, поэтому read() вызывать нельзя
                if stream.get_read_available() < chunk:
                    time.sleep(0.005)
                    continue
                pcm = np.frombuffer(stream.read(chunk, exception_on_overflow=False), np.int16)
                pcm = pcm.reshape(-1, channels)
                pcm = np.repeat(pcm, 2, axis=1) if channels == 1 else pcm[:, :2]
                frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(pcm).reshape(1, -1), "s16", "stereo")
                frame.sample_rate = rate
                for block in resampler.resample(frame):
                    block.pts = None
                    for packet in encoder.encode(block):
                        data = bytes(packet)
                        with self._lock:
                            targets = list(self._listeners.values())
                        for send in targets:
                            send(data)
        finally:
            if stream is not None:
                stream.close()
            pa.terminate()
