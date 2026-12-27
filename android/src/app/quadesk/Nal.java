package app.quadesk;

import java.io.ByteArrayOutputStream;

/** Достаёт SPS и PPS из ключевого кадра H.264 (Annex B). */
final class Nal {
    private Nal() {
    }

    /** Все части нужного типа вместе со стартовыми кодами; пусто, если их нет. */
    static byte[] find(byte[] d, int type) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        int start = next(d, 0);
        while (start < d.length) {
            int end = next(d, start + 3);
            if (start + 3 < d.length && (d[start + 3] & 31) == type) {
                out.write(0);
                int n = end;
                while (n > start + 4 && d[n - 1] == 0) n--;
                out.write(d, start, n - start);
            }
            start = end;
        }
        return out.toByteArray();
    }

    private static int next(byte[] d, int i) {
        for (; i + 2 < d.length; i++) if (d[i] == 0 && d[i + 1] == 0 && d[i + 2] == 1) return i;
        return d.length;
    }
}
