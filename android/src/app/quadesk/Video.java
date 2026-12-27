package app.quadesk;

import android.media.MediaCodec;
import android.media.MediaFormat;
import android.os.Build;
import android.view.Surface;

import java.nio.ByteBuffer;

/** Аппаратный декодер H.264 на поверхность. Все методы, кроме release(), зовёт поток чтения. */
final class Video {
    private MediaCodec codec;
    private Surface target;
    private int w, h;
    private long pts;
    private Thread drain;

    /** false - нужен новый ключевой кадр. */
    synchronized boolean feed(byte[] data, boolean key, int width, int height, Surface surface) {
        if (surface == null) return true;
        try {
            if (codec == null || width != w || height != h || surface != target) {
                release();
                if (!key) return false;
                open(data, width, height, surface);
            }
            long until = System.nanoTime() + 400_000_000L;
            int i;
            do {
                i = codec.dequeueInputBuffer(20_000);
            } while (i < 0 && System.nanoTime() < until);
            if (i < 0) throw new IllegalStateException(T.t("декодер не принимает кадры", "the decoder does not accept frames"));
            ByteBuffer b = codec.getInputBuffer(i);
            b.clear();
            b.put(data);
            pts += 16_000;
            codec.queueInputBuffer(i, 0, data.length, pts, 0);
            return true;
        } catch (Exception e) {
            release();
            return false;
        }
    }

    private void open(byte[] key, int width, int height, Surface surface) throws Exception {
        MediaFormat f = MediaFormat.createVideoFormat("video/avc", width, height);
        byte[] sps = Nal.find(key, 7), pps = Nal.find(key, 8);
        if (sps.length > 0 && pps.length > 0) {
            f.setByteBuffer("csd-0", ByteBuffer.wrap(sps));
            f.setByteBuffer("csd-1", ByteBuffer.wrap(pps));
        }
        f.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, Math.max(1 << 20, width * height * 3 / 2));
        f.setInteger(MediaFormat.KEY_PRIORITY, 0);
        MediaCodec c = MediaCodec.createDecoderByType("video/avc");
        try {
            if (Build.VERSION.SDK_INT >= 30 && c.getCodecInfo().getCapabilitiesForType("video/avc")
                    .isFeatureSupported("low-latency")) f.setInteger("low-latency", 1);
            c.configure(f, surface, null, 0);
            c.start();
        } catch (Exception e) {
            c.release();
            throw e;
        }
        codec = c;
        target = surface;
        w = width;
        h = height;
        drain = new Thread(() -> drain(c), "video-out");
        drain.start();
    }

    private static void drain(MediaCodec c) {
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        try {
            while (!Thread.currentThread().isInterrupted()) {
                int i = c.dequeueOutputBuffer(info, 50_000);
                if (i >= 0) c.releaseOutputBuffer(i, true);
            }
        } catch (IllegalStateException ignored) {
            // декодер остановлен
        }
    }

    synchronized void release() {
        MediaCodec c = codec;
        codec = null;
        target = null;
        if (c == null) return;
        drain.interrupt();
        try {
            drain.join(300);
        } catch (InterruptedException ignored) {
        }
        try {
            c.stop();
        } catch (IllegalStateException ignored) {
        }
        c.release();
    }
}
