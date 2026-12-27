package app.quadesk;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.SurfaceTexture;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.widget.FrameLayout;

import org.json.JSONObject;

/**
 * Экран ПК: картинка, масштаб, курсор и жесты.
 * Касание: тап - клик, палец - прокрутка (при увеличении - сдвиг), удержание - правая кнопка,
 * удержание и сдвиг - перетаскивание, два пальца - прокрутка и масштаб.
 * Тачпад: палец двигает курсор, клик всегда в точке курсора.
 */
final class RemoteView extends FrameLayout {
    interface Input {
        void mouse(String action, int x, int y, String button);

        void wheel(int x, int y, int dy, int dx);
    }

    private final Input input;
    private final TextureView video;
    private final Overlay overlay;
    private final Video decoder = new Video();
    private volatile Surface surface;
    private volatile boolean h264;

    // JPEG-кадры собираются в одну картинку
    private final Object picLock = new Object();
    private Bitmap pic;
    private Canvas picCanvas;

    private volatile int rw, rh;          // размер экрана ПК
    private float base = 1, zoom = 1, px, py;
    private float cx = -1, cy = -1;       // курсор в точках экрана ПК
    private boolean cursorMessages, padMode;
    private long localMoveAt;
    private final float dp;

    RemoteView(Context c, Input input) {
        super(c);
        this.input = input;
        dp = getResources().getDisplayMetrics().density;
        setBackgroundColor(Color.BLACK);
        video = new TextureView(c);
        video.setOpaque(false);
        video.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
            @Override
            public void onSurfaceTextureAvailable(SurfaceTexture st, int w, int h) {
                surface = new Surface(st);
                place();
            }

            @Override
            public void onSurfaceTextureSizeChanged(SurfaceTexture st, int w, int h) {
                place();
            }

            @Override
            public boolean onSurfaceTextureDestroyed(SurfaceTexture st) {
                Surface old = surface;
                surface = null;
                decoder.release();
                if (old != null) old.release();
                return true;
            }

            @Override
            public void onSurfaceTextureUpdated(SurfaceTexture st) {
            }
        });
        addView(video, new LayoutParams(-1, -1));
        overlay = new Overlay(c);
        addView(overlay, new LayoutParams(-1, -1));
    }

    // ------------------------------------------------------------- картинка

    /** Зовёт поток чтения. */
    boolean frame(JSONObject h, byte[] data) {
        int w = h.optInt("width"), ht = h.optInt("height"), sw = h.optInt("scaled_w"), sh = h.optInt("scaled_h");
        if (w <= 0 || ht <= 0 || sw <= 0 || sh <= 0 || sw > 8192 || sh > 8192) return true;
        boolean key = h.optBoolean("key"), isVideo = "h264".equals(h.optString("codec")), ok;
        if (isVideo) {
            ok = decoder.feed(data, key, sw, sh, surface);
        } else {
            Bitmap part = BitmapFactory.decodeByteArray(data, 0, data.length);
            synchronized (picLock) {
                ok = part != null;
                if (ok && (pic == null || pic.getWidth() != sw || pic.getHeight() != sh)) {
                    ok = key;
                    if (key) {
                        pic = Bitmap.createBitmap(sw, sh, Bitmap.Config.ARGB_8888);
                        picCanvas = new Canvas(pic);
                    }
                }
                if (ok) picCanvas.drawBitmap(part, h.optInt("px"), h.optInt("py"), null);
            }
            overlay.postInvalidateOnAnimation();
        }
        int hx = h.optInt("cx", -1), hy = h.optInt("cy", -1);
        if (w != rw || ht != rh || isVideo != h264 || hx >= 0) post(() -> {
            boolean size = w != rw || ht != rh;
            rw = w;
            rh = ht;
            h264 = isVideo;
            // Старый агент рисует курсор прямо на картинке и присылает координаты с кадром
            if (!cursorMessages && hx >= 0 && System.currentTimeMillis() - localMoveAt > 400) {
                cx = hx;
                cy = hy;
            }
            if (size) fit();
            else overlay.invalidate();
        });
        return ok;
    }

    void cursor(int x, int y) {
        post(() -> {
            cursorMessages = true;
            if (System.currentTimeMillis() - localMoveAt < 300) return;
            cx = x;
            cy = y;
            overlay.invalidate();
        });
    }

    /** Новое соединение: способ передачи курсора мог измениться. */
    void reset() {
        cursorMessages = false;
        fit();
    }

    void close() {
        decoder.release();
    }

    void setPadMode(boolean on) {
        padMode = on;
        if (cx < 0) {
            cx = rw / 2f;
            cy = rh / 2f;
        }
        overlay.invalidate();
    }

    @Override
    protected void onSizeChanged(int w, int h, int ow, int oh) {
        super.onSizeChanged(w, h, ow, oh);
        fit();
    }

    private void fit() {
        if (rw > 0 && getWidth() > 0) base = Math.min(getWidth() / (float) rw, getHeight() / (float) rh);
        // Когда открылась клавиатура, держим на виду место последнего действия
        if (zoom > 1.01f && cx >= 0) show(cx, cy);
        place();
    }

    private void show(float x, float y) {
        float s = base * zoom, m = 40 * dp, sx = px + x * s, sy = py + y * s;
        if (sx < m) px += m - sx;
        else if (sx > getWidth() - m) px -= sx - (getWidth() - m);
        if (sy < m) py += m - sy;
        else if (sy > getHeight() - m) py -= sy - (getHeight() - m);
    }

    private void place() {
        if (rw <= 0 || getWidth() <= 0 || getHeight() <= 0) return;
        float s = base * zoom, w = rw * s, h = rh * s;
        px = w <= getWidth() ? (getWidth() - w) / 2 : Math.min(0, Math.max(getWidth() - w, px));
        py = h <= getHeight() ? (getHeight() - h) / 2 : Math.min(0, Math.max(getHeight() - h, py));
        Matrix m = new Matrix();
        m.setScale(w / getWidth(), h / getHeight());
        m.postTranslate(px, py);
        video.setTransform(m);
        video.invalidate();
        overlay.invalidate();
    }

    private final class Overlay extends View {
        private final Paint smooth = new Paint(Paint.FILTER_BITMAP_FLAG), fill = new Paint(1), line = new Paint(1);
        private final Path arrow = new Path();

        Overlay(Context c) {
            super(c);
            float[] p = {0, 0, 0, 18, 4, 14, 8, 22, 11, 21, 7, 13, 13, 13};
            arrow.moveTo(0, 0);
            for (int i = 2; i < p.length; i += 2) arrow.lineTo(p[i], p[i + 1]);
            arrow.close();
            fill.setColor(Color.WHITE);
            line.setStyle(Paint.Style.STROKE);
            line.setStrokeWidth(1.2f);
        }

        @Override
        protected void onDraw(Canvas c) {
            float s = base * zoom;
            if (rw > 0 && !h264) {
                synchronized (picLock) {
                    if (pic != null) {
                        c.drawColor(Color.BLACK);
                        c.save();
                        c.translate(px, py);
                        c.scale(rw * s / pic.getWidth(), rh * s / pic.getHeight());
                        c.drawBitmap(pic, 0, 0, smooth);
                        c.restore();
                    }
                }
            }
            if (cx >= 0 && rw > 0 && (cursorMessages || padMode)) {
                c.save();
                c.translate(px + cx * s, py + cy * s);
                c.scale(dp * 0.8f, dp * 0.8f);
                c.drawPath(arrow, fill);
                c.drawPath(arrow, line);
                c.restore();
            }
        }
    }

    // ---------------------------------------------------------------- жесты

    private float x0, y0, lastX, lastY, tapX, tapY, wheelY, wheelX;
    private long tapAt, twoAt;
    private int dragX, dragY;
    private boolean moved, held, dragging, two, twoMoved, scaling;
    private float midX, midY, dist, zoom0;
    private final Runnable hold = () -> {
        held = true;
        performHapticFeedback(HapticFeedbackConstants.LONG_PRESS);
    };

    private int rx(float x) {
        return Math.round(Math.max(0, Math.min(rw - 1, (x - px) / (base * zoom))));
    }

    private int ry(float y) {
        return Math.round(Math.max(0, Math.min(rh - 1, (y - py) / (base * zoom))));
    }

    private void moveTo(float x, float y) {
        cx = Math.max(0, Math.min(rw - 1, x));
        cy = Math.max(0, Math.min(rh - 1, y));
        localMoveAt = System.currentTimeMillis();
        overlay.invalidate();
    }

    private void click(String button) {
        int x = Math.round(cx), y = Math.round(cy);
        input.mouse("move", x, y, button);
        input.mouse("down", x, y, button);
        input.mouse("up", x, y, button);
    }

    private void scroll(float dx, float dy) {
        wheelX -= dx / dp * 3;
        wheelY += dy / dp * 3;
        int v = (int) wheelY / 20 * 20, h = (int) wheelX / 20 * 20;
        if (v == 0 && h == 0) return;
        wheelY -= v;
        wheelX -= h;
        input.wheel(Math.round(cx), Math.round(cy), v, h);
    }

    @Override
    public boolean onInterceptTouchEvent(MotionEvent e) {
        return true;
    }

    @Override
    public boolean onTouchEvent(MotionEvent e) {
        if (rw <= 0) return true;
        float x = e.getX(), y = e.getY();
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                x0 = lastX = x;
                y0 = lastY = y;
                moved = held = dragging = two = false;
                wheelX = wheelY = 0;
                postDelayed(hold, 420);
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
                removeCallbacks(hold);
                endDrag();
                if (e.getPointerCount() == 2) {
                    two = true;
                    twoMoved = scaling = false;
                    twoAt = e.getEventTime();
                    measure(e);
                    zoom0 = zoom;
                    distStart = dist;
                    midX0 = midX;
                    midY0 = midY;
                }
                break;
            case MotionEvent.ACTION_MOVE:
                if (two) {
                    if (e.getPointerCount() >= 2) moveTwo(e);
                } else {
                    moveOne(x, y);
                }
                break;
            case MotionEvent.ACTION_UP:
                removeCallbacks(hold);
                if (two) {
                    if (!twoMoved && e.getEventTime() - twoAt < 350) {
                        if (!padMode) moveTo(rx(midX0), ry(midY0));
                        click("right");
                    }
                } else if (dragging) {
                    endDrag();
                } else if (held || !moved) {
                    tap(e.getEventTime());
                }
                two = false;
                break;
            case MotionEvent.ACTION_CANCEL:
                removeCallbacks(hold);
                endDrag();
                two = false;
                break;
            default:
        }
        return true;
    }

    private float distStart, midX0, midY0;

    private void tap(long now) {
        if (!padMode) {
            // Второй тап двойного щелчка попадает ровно туда же, иначе Windows его не засчитает
            boolean again = !held && now - tapAt < 400 && Math.hypot(x0 - tapX, y0 - tapY) < 28 * dp;
            if (!again) moveTo(rx(x0), ry(y0));
            tapX = x0;
            tapY = y0;
            tapAt = now;
        }
        click(held ? "right" : "left");
    }

    private void endDrag() {
        if (dragging) input.mouse("up", dragX, dragY, "left");
        dragging = false;
    }

    private void moveOne(float x, float y) {
        if (!moved) {
            if (Math.hypot(x - x0, y - y0) < 8 * dp) return;
            moved = true;
            removeCallbacks(hold);
            if (!padMode && !held) moveTo(rx(x0), ry(y0));
            if (!held) {
                lastX = x;
                lastY = y;
            }
        }
        float dx = x - lastX, dy = y - lastY;
        lastX = x;
        lastY = y;
        if (held && !dragging) {
            if (!padMode) moveTo(rx(x0), ry(y0));
            dragging = true;
            input.mouse("down", Math.round(cx), Math.round(cy), "left");
        }
        if (padMode) {
            // Быстрое движение проходит дальше, медленное точнее
            float gain = Math.min(2.2f, 0.8f + (float) Math.hypot(dx, dy) / (10 * dp)) / (base * zoom);
            moveTo(cx + dx * gain, cy + dy * gain);
            if (zoom > 1.01f) {
                show(cx, cy);
                place();
            }
        } else if (dragging) {
            moveTo(rx(x), ry(y));
        } else if (zoom > 1.01f) {
            px += dx;
            py += dy;
            place();
            return;
        } else {
            scroll(dx, dy);
            return;
        }
        dragX = Math.round(cx);
        dragY = Math.round(cy);
        input.mouse("move", dragX, dragY, "left");
    }

    private void measure(MotionEvent e) {
        midX = (e.getX(0) + e.getX(1)) / 2;
        midY = (e.getY(0) + e.getY(1)) / 2;
        dist = (float) Math.hypot(e.getX(0) - e.getX(1), e.getY(0) - e.getY(1));
    }

    private void moveTwo(MotionEvent e) {
        float ox = midX, oy = midY;
        measure(e);
        if (!twoMoved) {
            boolean pinch = Math.abs(dist - distStart) > 22 * dp;
            if (!pinch && Math.hypot(midX - midX0, midY - midY0) < 12 * dp) return;
            twoMoved = true;
            scaling = pinch;
            distStart = dist;
            if (!pinch && !padMode) moveTo(rx(midX0), ry(midY0));
        }
        if (!scaling) {
            scroll(midX - ox, midY - oy);
            return;
        }
        float z = Math.max(1, Math.min(8, zoom0 * dist / Math.max(1, distStart))), k = z / zoom;
        px = midX - (ox - px) * k;
        py = midY - (oy - py) * k;
        zoom = z;
        place();
    }
}
