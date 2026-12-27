package app.quadesk;

import org.json.JSONObject;
import java.io.*;
import java.nio.ByteBuffer;
import java.util.concurrent.atomic.*;

/** Гоняет Link на компьютере: LinkTest адрес секунд файл_для_видео [input] */
public class LinkTest {
    public static void main(String[] a) throws Exception {
        PrintStream log = new PrintStream(new FileOutputStream(FileDescriptor.out), true, "UTF-8");
        Pc pc = Pc.parse(a[0], "Тест");
        String[] typed = {java.net.URLDecoder.decode(System.getProperty("first", ""), "UTF-8"), java.net.URLDecoder.decode(System.getProperty("second", ""), "UTF-8")};
        AtomicInteger asked = new AtomicInteger();
        AtomicReference<Link> self = new AtomicReference<>();
        Auth.store = id -> typed[Math.min(asked.get(), 1)];
        JSONObject pong = Wire.probe(pc);
        log.println("PROBE " + (pong == null ? "null" : pong.optString("hostname") + " " + pong.optString("version", "1.x")));
        AtomicInteger frames = new AtomicInteger(), ups = new AtomicInteger(), cursors = new AtomicInteger(), sound = new AtomicInteger();
        AtomicReference<String> codec = new AtomicReference<>("");
        OutputStream dump = new BufferedOutputStream(new FileOutputStream(a[2]));
        Link link = new Link(pc, new Link.Listener() {
            public void onState(boolean c, String t) { if (c) ups.incrementAndGet(); log.println("STATE " + c + " " + t.replace('\n', ' ')); }
            public void onPong(JSONObject p) { }
            public boolean onFrame(JSONObject h, byte[] d) {
                frames.incrementAndGet();
                codec.set(h.optString("codec", "jpeg") + " " + h.optInt("scaled_w") + "x" + h.optInt("scaled_h") + " экран " + h.optInt("width") + "x" + h.optInt("height"));
                try {
                    if ("h264".equals(h.optString("codec"))) {
                        if (h.optBoolean("key") && (Nal.find(d, 7).length < 8 || Nal.find(d, 8).length < 6)) log.println("НЕТ SPS/PPS");
                        dump.write(d);
                    } else if (h.optBoolean("key")) {
                        java.awt.image.BufferedImage i = javax.imageio.ImageIO.read(new ByteArrayInputStream(d));
                        if (i.getWidth() != h.optInt("scaled_w")) log.println("РАЗМЕР НЕ ТОТ");
                    }
                } catch (IOException e) { log.println("ОШИБКА " + e); }
                return true;
            }
            public void onCursor(int x, int y) { cursors.incrementAndGet(); }
            public void onAudio(byte[] o) { sound.incrementAndGet(); }
            public void onPassword(String id, String why) {
                log.println("PASSWORD " + id + " [" + why + "]");
                if (asked.incrementAndGet() > 1) return;
                new Thread(() -> self.get().retry()).start();
            }
            public void onError(String t) { log.println("ERROR " + t); }
        }, 60, 84, 1920);
        self.set(link);
        link.start();
        if (a.length > 3) {
            Thread.sleep(1000);
            for (int i = 0; i < 500; i++) link.mouse("move", i, i, "left");
            link.mouse("down", 499, 499, "left"); link.mouse("up", 499, 499, "left");
            link.text("Привет 🙂"); link.key("enter"); link.combo("ctrl", "c"); link.wheel(5, 6, 120, 0);
        }
        Thread.sleep(Integer.parseInt(a[1]) * 1000L / 2);
        link.configure(30, 70, 1280, 1);
        Thread.sleep(Integer.parseInt(a[1]) * 1000L / 2);
        link.stop(); Thread.sleep(300); dump.close();
        log.println("ИТОГ кадров " + frames + " (" + codec + ") подключений " + ups + " курсор " + cursors);
        System.exit(0);
    }
}
