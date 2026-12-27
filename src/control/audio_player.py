# -*- coding: utf-8 -*-
"""Воспроизведение звука удалённого ПК (Opus) с небольшой задержкой."""

import queue
import threading

import av
import numpy as np
import pyaudiowpatch as pyaudio

RATE = 48000
MAX_QUEUE = 10  # 200 мс: если накопилось больше, старое выбрасываем


class AudioPlayer:
    def __init__(self):
        self._queue: queue.Queue = queue.Queue(MAX_QUEUE)
        self._running = True
        threading.Thread(target=self._run, daemon=True, name="audio-player").start()

    def push(self, data: bytes):
        while True:
            try:
                self._queue.put_nowait(data)
                return
            except queue.Full:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass

    def stop(self):
        self._running = False

    def _run(self):
        pa = pyaudio.PyAudio()
        stream = None
        try:
            decoder = av.CodecContext.create("opus", "r")
            resampler = av.AudioResampler("s16", "stereo", RATE)
            while self._running:
                try:
                    data = self._queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                try:
                    if stream is None:
                        stream = pa.open(format=pyaudio.paInt16, channels=2, rate=RATE, output=True,
                                         frames_per_buffer=960)
                    for frame in decoder.decode(av.Packet(data)):
                        for block in resampler.resample(frame):
                            stream.write(np.ascontiguousarray(block.to_ndarray()).tobytes())
                except (OSError, av.FFmpegError):
                    # Сменилось устройство вывода: откроем заново на следующем пакете
                    if stream is not None:
                        stream.close()
                        stream = None
        finally:
            if stream is not None:
                stream.close()
            pa.terminate()
