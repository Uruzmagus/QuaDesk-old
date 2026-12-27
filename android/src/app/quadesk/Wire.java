package app.quadesk;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;

/** Пакеты QuaDesk: длина заголовка, длина данных, JSON, данные. */
final class Wire {
    static final class Packet {
        final JSONObject head;
        final byte[] data;

        Packet(JSONObject head, byte[] data) {
            this.head = head;
            this.data = data;
        }

        String type() {
            return head.optString("type");
        }
    }

    private Wire() {
    }

    static void write(OutputStream out, JSONObject head) throws IOException {
        byte[] h = head.toString().getBytes(StandardCharsets.UTF_8);
        out.write(ByteBuffer.allocate(8 + h.length).putInt(h.length).putInt(0).put(h).array());
        out.flush();
    }

    static Packet read(DataInputStream in) throws IOException {
        int h = in.readInt(), d = in.readInt();
        if (h < 0 || h > 10 << 20 || d < 0 || d > 64 << 20) throw new IOException(T.t("Непонятный ответ компьютера", "Unexpected reply from the computer"));
        byte[] head = new byte[h], data = new byte[d];
        in.readFully(head);
        in.readFully(data);
        try {
            return new Packet(new JSONObject(new String(head, StandardCharsets.UTF_8)), data);
        } catch (JSONException e) {
            throw new IOException(T.t("Непонятный ответ компьютера", "Unexpected reply from the computer"));
        }
    }

    static JSONObject msg(String type, Object... pairs) {
        try {
            JSONObject o = new JSONObject().put("type", type);
            for (int i = 0; i < pairs.length; i += 2) o.put((String) pairs[i], pairs[i + 1]);
            return o;
        } catch (JSONException e) {
            throw new IllegalArgumentException(e);
        }
    }

    static Socket open(Pc pc, int timeout) throws IOException {
        return open(pc, timeout, true);
    }

    /** Соединяется с ПК напрямую или через ПК-мост и входит по паролю, если он нужен. */
    private static Socket open(Pc pc, int timeout, boolean login) throws IOException {
        String first = pc.bridge.isEmpty() ? pc.ip : pc.bridge;
        Socket s = new Socket();
        try {
            s.setTcpNoDelay(true);
            s.setKeepAlive(true);
            s.connect(new InetSocketAddress(Pc.host(first), Pc.port(first)), timeout);
            s.setSoTimeout(timeout + 5000);
            if (!pc.bridge.isEmpty()) {
                Auth.login(s, pc.bridge);
                write(s.getOutputStream(), msg("bridge_connect", "target_ip", Pc.host(pc.ip), "target_port", Pc.port(pc.ip)));
                // Без буфера: лишнего из потока не берём
                Packet p = read(new DataInputStream(s.getInputStream()));
                if (!"bridge_ready".equals(p.type())) throw new IOException(p.head.optString("message", T.t("Мост не ответил", "The bridge did not respond")));
            }
            if (login) Auth.login(s, pc.id());
            return s;
        } catch (IOException | RuntimeException e) {
            s.close();
            throw e;
        }
    }

    /** Короткий опрос. null - агент не отвечает. */
    static JSONObject probe(Pc pc) {
        try (Socket s = open(pc, 4000, false)) {
            write(s.getOutputStream(), msg("ping"));
            Packet p = read(new DataInputStream(s.getInputStream()));
            return "pong".equals(p.type()) ? p.head : null;
        } catch (IOException | RuntimeException e) {
            return null;
        }
    }
}
