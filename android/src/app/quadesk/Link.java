package app.quadesk;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.Socket;
import java.util.ArrayDeque;

/** Живое соединение с экраном ПК: само переподключается, кадры отдаёт в потоке чтения. */
final class Link {
    interface Listener {
        /** connected=false: text объясняет, что происходит. */
        void onState(boolean connected, String text);

        void onPong(JSONObject pong);

        /** Возврат из метода подтверждает кадр. false - нужен новый ключевой кадр. */
        boolean onFrame(JSONObject head, byte[] data);

        void onCursor(int x, int y);

        void onAudio(byte[] opus);

        void onError(String text);

        /** Соединение ждёт retry(). */
        void onPassword(String id, String why);
    }

    private final Pc pc;
    private final Listener out;
    private final ArrayDeque<JSONObject> queue = new ArrayDeque<>();
    private volatile boolean running = true;
    private volatile boolean waiting;
    private volatile Socket socket;
    private int fps, quality, width, monitor = 1;
    private boolean audio;

    Link(Pc pc, Listener out, int fps, int quality, int width) {
        this.pc = pc;
        this.out = out;
        this.fps = fps;
        this.quality = quality;
        this.width = width;
    }

    void start() {
        new Thread(this::loop, "link").start();
    }

    /** Пароль введён, можно пробовать снова. */
    void retry() {
        synchronized (queue) {
            waiting = false;
            queue.notifyAll();
        }
    }

    void stop() {
        running = false;
        close(socket);
        synchronized (queue) {
            queue.notifyAll();
        }
    }

    synchronized void configure(int fps, int quality, int width, int monitor) {
        this.fps = fps;
        this.quality = quality;
        this.width = width;
        this.monitor = monitor;
        send(stream("update_stream"));
    }

    synchronized void setAudio(boolean on) {
        audio = on;
        send(Wire.msg("audio", "on", on));
    }

    void mouse(String action, int x, int y, String button) {
        send(Wire.msg("mouse", "action", action, "x", x, "y", y, "button", button));
    }

    void wheel(int x, int y, int dy, int dx) {
        send(Wire.msg("mouse", "action", "wheel", "x", x, "y", y, "delta", dy, "hdelta", dx));
    }

    void key(String name) {
        send(Wire.msg("key", "key", name));
    }

    void text(String s) {
        send(Wire.msg("key", "text", s));
    }

    void combo(String... keys) {
        JSONArray a = new JSONArray();
        for (String k : keys) a.put(k);
        send(Wire.msg("key", "combo", a));
    }

    private synchronized JSONObject stream(String type) {
        return Wire.msg(type, "fps", fps, "quality", quality, "max_width", width, "monitor_index", monitor,
                "client_cursor", true, "codecs", new JSONArray().put("h264"));
    }

    void send(JSONObject m) {
        synchronized (queue) {
            if (socket == null) return;
            // Из подряд идущих движений мыши важно только последнее
            JSONObject last = queue.peekLast();
            if (last != null && isMove(m) && isMove(last)) queue.pollLast();
            queue.add(m);
            queue.notifyAll();
        }
    }

    private static boolean isMove(JSONObject m) {
        return "mouse".equals(m.optString("type")) && "move".equals(m.optString("action"));
    }

    private void loop() {
        boolean was = false;
        while (running) {
            out.onState(false, was ? T.t("Связь потеряна, переподключаюсь…", "Connection lost, reconnecting…") : T.t("Подключаюсь…", "Connecting…"));
            String why;
            Auth.Needed ask = null;
            Socket s = null;
            Thread writer = null;
            try {
                s = Wire.open(pc, 6000);
                was = true;
                final Socket mine = s;
                final boolean[] modern = {false};
                synchronized (queue) {
                    queue.clear();
                    socket = s;
                }
                if (!running) break;
                send(Wire.msg("ping"));
                send(stream("start_stream"));
                synchronized (this) {
                    if (audio) send(Wire.msg("audio", "on", true));
                }
                writer = new Thread(() -> writeLoop(mine, modern), "link-out");
                writer.start();
                // Агент отвечает на проверку связи каждые 4 с, поэтому долгая тишина - это обрыв
                s.setSoTimeout(15000);
                DataInputStream in = new DataInputStream(new BufferedInputStream(s.getInputStream(), 1 << 16));
                boolean first = true;
                while (running) {
                    Wire.Packet p = Wire.read(in);
                    if (first) {
                        first = false;
                        out.onState(true, "");
                    }
                    switch (p.type()) {
                        case "frame":
                            boolean ok = out.onFrame(p.head, p.data);
                            send(Wire.msg("frame_ack", "seq", p.head.optInt("seq")));
                            if (!ok) send(Wire.msg("request_keyframe"));
                            break;
                        case "cursor":
                            out.onCursor(p.head.optInt("x"), p.head.optInt("y"));
                            break;
                        case "audio":
                            out.onAudio(p.data);
                            break;
                        case "pong":
                            modern[0] = p.head.has("version");
                            out.onPong(p.head);
                            break;
                        case "error":
                            out.onError(p.head.optString("message"));
                            break;
                        default:
                    }
                }
                why = "";
            } catch (Auth.Needed e) {
                why = "";
                ask = e;
            } catch (IOException | RuntimeException e) {
                why = e.getMessage();
            } finally {
                synchronized (queue) {
                    socket = null;
                    queue.notifyAll();
                }
                close(s);
            }
            if (!running) break;
            if (ask != null) {
                out.onState(false, ask.getMessage());
                if (ask.ask()) {
                    waiting = true;
                    out.onPassword(ask.id, ask.reason.isEmpty() ? "" : ask.getMessage());
                    while (running && waiting) pause(60_000);
                } else {
                    pause(15_000);
                }
                continue;
            }
            out.onState(false, was ? T.t("Связь потеряна, переподключаюсь…", "Connection lost, reconnecting…")
                    : T.t("Не удаётся подключиться. Включён ли Tailscale на телефоне и сам компьютер?\n\n", "Cannot connect. Is Tailscale on this phone turned on, and the computer itself?\n\n") + why);
            pause(1500);
        }
    }

    private void writeLoop(Socket s, boolean[] modern) {
        try {
            OutputStream os = s.getOutputStream();
            long beat = System.nanoTime();
            while (running && socket == s) {
                JSONObject m;
                synchronized (queue) {
                    if (queue.isEmpty()) queue.wait(1000);
                    m = socket == s ? queue.poll() : null;
                }
                if (m != null) Wire.write(os, m);
                if (System.nanoTime() - beat > 4_000_000_000L) {
                    beat = System.nanoTime();
                    Wire.write(os, Wire.msg(modern[0] ? "hb" : "ping"));
                }
            }
        } catch (IOException | InterruptedException e) {
            close(s);
        }
    }

    private void pause(long ms) {
        synchronized (queue) {
            try {
                if (running && (ms < 60_000 || waiting)) queue.wait(ms);
            } catch (InterruptedException ignored) {
            }
        }
    }

    private static void close(Socket s) {
        try {
            if (s != null) s.close();
        } catch (IOException ignored) {
        }
    }
}
