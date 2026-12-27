package app.quadesk;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Компьютер из списка. */
final class Pc {
    static final int PORT = 49880;
    String name, ip, bridge;
    JSONArray macs = new JSONArray();
    // Состояние последней проверки, не сохраняется
    volatile Boolean online;
    volatile boolean modern;

    Pc(String name, String ip, String bridge) {
        this.name = name;
        this.ip = ip;
        this.bridge = bridge;
    }

    /** "IP" или "IP@IP_моста", возможен порт: "IP:порт". */
    static Pc parse(String text, String name) {
        String[] p = text.trim().split("@", 2);
        String ip = p[0].trim(), bridge = p.length > 1 ? p[1].trim() : "";
        if (ip.isEmpty() || !ip.matches("[A-Za-z0-9._-]+(:\\d{1,5})?")
                || !bridge.isEmpty() && !bridge.matches("[A-Za-z0-9._-]+(:\\d{1,5})?")) return null;
        return new Pc(name.trim().isEmpty() ? ip : name.trim(), ip, bridge);
    }

    String id() {
        return bridge.isEmpty() ? ip : ip + "@" + bridge;
    }

    static String host(String addr) {
        int i = addr.indexOf(':');
        return i < 0 ? addr : addr.substring(0, i);
    }

    static int port(String addr) {
        int i = addr.indexOf(':');
        return i < 0 ? PORT : Integer.parseInt(addr.substring(i + 1));
    }

    JSONObject json() throws JSONException {
        return new JSONObject().put("name", name).put("ip", ip).put("bridge", bridge).put("macs", macs);
    }

    static Pc from(JSONObject o) {
        Pc pc = new Pc(o.optString("name"), o.optString("ip"), o.optString("bridge"));
        if (o.optJSONArray("macs") != null) pc.macs = o.optJSONArray("macs");
        return pc;
    }
}
