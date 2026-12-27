package app.quadesk;

import org.json.JSONObject;

import java.io.DataInputStream;
import java.io.IOException;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import javax.crypto.Mac;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;

/** Вход по паролю, пара к src/common/auth.py. Сам пароль по сети не уходит. */
final class Auth {
    interface Store {
        /** Пароль для адреса или "". */
        String get(String id);
    }

    /** Нужен пароль. reason: "" - нет пароля, "wrong", "blocked", "unset", "fake". */
    static final class Needed extends IOException {
        final String id, reason;

        Needed(String id, String reason) {
            super(text(reason));
            this.id = id;
            this.reason = reason;
        }

        /** Другой пароль может помочь. */
        boolean ask() {
            return reason.isEmpty() || reason.equals("wrong");
        }

        private static String text(String reason) {
            switch (reason) {
                case "":
                    return T.t("Нужен пароль", "Password required");
                case "wrong":
                    return T.t("Неверный пароль", "Wrong password");
                case "blocked":
                    return T.t("Слишком много неверных паролей. Повторите через 10 минут",
                            "Too many wrong passwords. Try again in 10 minutes");
                case "unset":
                    return T.t("На компьютере ещё не задан пароль: откройте там окно агента и нажмите «Пароль»",
                            "No password is set on that computer yet: open the agent window there and click “Password”");
                default:
                    return T.t("Компьютер не подтвердил, что знает пароль. Возможно, это другой компьютер",
                            "The computer could not prove it knows the password. It may be a different computer");
            }
        }
    }

    static volatile Store store = id -> "";
    private static final Map<String, byte[]> KEYS = new ConcurrentHashMap<>();
    // Отвергнутый пароль повторно не отправляем: агент закрыл бы вход после десяти ошибок
    private static final Map<String, String> REJECTED = new ConcurrentHashMap<>();
    private static final SecureRandom RANDOM = new SecureRandom();

    private Auth() {
    }

    /** Агенты без пароля и старые версии поля auth не присылают. */
    static void login(Socket s, String id) throws IOException {
        DataInputStream in = new DataInputStream(s.getInputStream());
        Wire.write(s.getOutputStream(), Wire.msg("ping"));
        Wire.Packet p;
        do p = Wire.read(in); while (!p.type().equals("pong"));
        JSONObject ask = p.head.optJSONObject("auth");
        if (ask == null) return;
        if (ask.optBoolean("unset")) throw new Needed(id, "unset");
        String password = store.get(id), nonce = ask.optString("nonce");
        if (password.isEmpty()) throw new Needed(id, "");
        if (password.equals(REJECTED.get(id))) throw new Needed(id, "wrong");
        int rounds = ask.optInt("rounds");
        // Чужой компьютер не должен выпросить слабый отпечаток пароля
        if (rounds < 100_000 || rounds > 2_000_000) throw new Needed(id, "fake");
        byte[] key = key(password, ask.optString("salt"), rounds);
        byte[] r = new byte[16];
        RANDOM.nextBytes(r);
        String cnonce = hex(r);
        Wire.write(s.getOutputStream(), Wire.msg("auth", "cnonce", cnonce, "mac", mac(key, "client", nonce, cnonce)));
        p = Wire.read(in);
        if (!p.type().equals("auth_ok")) {
            String reason = p.head.optString("reason");
            if (reason.isEmpty()) {
                reason = "wrong";
                REJECTED.put(id, password);
            }
            throw new Needed(id, reason);
        }
        if (!MessageDigest.isEqual(mac(key, "agent", nonce, cnonce).getBytes(StandardCharsets.UTF_8),
                p.head.optString("mac").getBytes(StandardCharsets.UTF_8))) throw new Needed(id, "fake");
    }

    private static byte[] key(String password, String salt, int rounds) throws IOException {
        String entry = rounds + "|" + salt + "|" + password;
        byte[] k = KEYS.get(entry);
        if (k != null) return k;
        try {
            byte[] raw = new byte[salt.length() / 2];
            for (int i = 0; i < raw.length; i++) raw[i] = (byte) Integer.parseInt(salt.substring(2 * i, 2 * i + 2), 16);
            k = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
                    .generateSecret(new PBEKeySpec(password.toCharArray(), raw, rounds, 256)).getEncoded();
        } catch (GeneralSecurityException | IllegalArgumentException e) {
            throw new IOException(e);
        }
        KEYS.put(entry, k);
        return k;
    }

    private static String mac(byte[] key, String who, String nonce, String cnonce) throws IOException {
        try {
            Mac m = Mac.getInstance("HmacSHA256");
            m.init(new SecretKeySpec(key, "HmacSHA256"));
            return hex(m.doFinal((who + "|" + nonce + "|" + cnonce).getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException e) {
            throw new IOException(e);
        }
    }

    private static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(Character.forDigit(x >> 4 & 15, 16)).append(Character.forDigit(x & 15, 16));
        return s.toString();
    }
}
