package app.quadesk;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStream;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Список компьютеров. */
public final class MainActivity extends Activity {
    private final List<Pc> list = new ArrayList<>();
    private final ExecutorService pool = Executors.newCachedThreadPool();
    private final Handler ui = new Handler(Looper.getMainLooper());
    private SharedPreferences prefs;
    private LinearLayout cards;
    private TextView hint;
    private int pending;
    private final Runnable tick = this::check;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        prefs = getSharedPreferences("app", MODE_PRIVATE);
        Passwords.init(this);
        load();
        int p = Ui.dp(this, 16);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        LinearLayout top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setPadding(p, p / 2, p / 2, p / 2);
        TextView title = Ui.text(this, T.t("Мои компьютеры", "My computers"), 22, Ui.TEXT);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        top.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        TextView add = Ui.text(this, "+", 26, Ui.TEXT);
        add.setGravity(Gravity.CENTER);
        add.setContentDescription(T.t("Добавить компьютер", "Add computer"));
        add.setBackground(Ui.button(this, Ui.CARD, Ui.EDGE, 24));
        add.setOnClickListener(v -> edit(null));
        top.addView(add, new LinearLayout.LayoutParams(Ui.dp(this, 48), Ui.dp(this, 48)));
        root.addView(top);
        hint = Ui.text(this, T.t("Ни один компьютер не отвечает. Нажмите, чтобы открыть Tailscale и включить его.", "No computer responds. Tap to open Tailscale and turn it on."), 15, Ui.TEXT);
        hint.setPadding(p, p, p, p);
        hint.setBackground(Ui.button(this, 0xFF3D2B12, 0xFF9E6A03, 12));
        hint.setVisibility(View.GONE);
        hint.setOnClickListener(v -> openTailscale());
        LinearLayout.LayoutParams hp = new LinearLayout.LayoutParams(-1, -2);
        hp.setMargins(p, p / 2, p, p / 2);
        root.addView(hint, hp);
        cards = new LinearLayout(this);
        cards.setOrientation(LinearLayout.VERTICAL);
        cards.setPadding(p, 0, p, p);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(cards);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        FrameRoot.set(this, root);
        show();
    }

    /** Отступы под системные панели. */
    private static final class FrameRoot {
        static void set(Activity a, View root) {
            android.widget.FrameLayout f = new android.widget.FrameLayout(a);
            f.setBackgroundColor(Ui.BG);
            f.addView(root);
            Ui.insets(f, false);
            if (android.os.Build.VERSION.SDK_INT >= 30) a.getWindow().setDecorFitsSystemWindows(false);
            a.setContentView(f);
        }
    }

    @Override
    protected void onStart() {
        super.onStart();
        check();
    }

    @Override
    protected void onStop() {
        super.onStop();
        ui.removeCallbacks(tick);
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        pool.shutdownNow();
    }

    // -------------------------------------------------------------- список

    private void load() {
        try {
            String saved = prefs.getString("pcs", null);
            if (saved == null) {
                try (InputStream in = getAssets().open("pcs.json")) {
                    byte[] b = new byte[in.available()];
                    int n = 0, k;
                    while (n < b.length && (k = in.read(b, n, b.length - n)) > 0) n += k;
                    saved = new String(b, 0, n, StandardCharsets.UTF_8);
                } catch (IOException e) {
                    saved = "[]";
                }
            }
            JSONArray a = new JSONArray(saved);
            for (int i = 0; i < a.length(); i++) list.add(Pc.from(a.getJSONObject(i)));
        } catch (JSONException ignored) {
        }
    }

    private void save() {
        JSONArray a = new JSONArray();
        try {
            for (Pc pc : list) a.put(pc.json());
        } catch (JSONException ignored) {
        }
        prefs.edit().putString("pcs", a.toString()).apply();
    }

    private void show() {
        cards.removeAllViews();
        if (list.isEmpty()) {
            TextView t = Ui.text(this, T.t("Нажмите «+» и введите Tailscale-адрес компьютера, например 100.101.102.103", "Tap “+” and enter the computer’s Tailscale address, for example 100.101.102.103"), 16, Ui.DIM);
            t.setPadding(0, Ui.dp(this, 24), 0, 0);
            cards.addView(t);
        }
        for (Pc pc : list) {
            LinearLayout card = new LinearLayout(this);
            card.setGravity(Gravity.CENTER_VERTICAL);
            int p = Ui.dp(this, 16);
            card.setPadding(p, p, p, p);
            card.setBackground(Ui.button(this, Ui.CARD, Ui.EDGE, 12));
            View dot = new View(this);
            dot.setBackground(Ui.shape(this, pc.online == null ? Ui.DIM : pc.online ? Ui.GREEN : 0xFF484F58, 0, 6));
            LinearLayout.LayoutParams dp = new LinearLayout.LayoutParams(Ui.dp(this, 12), Ui.dp(this, 12));
            dp.rightMargin = p;
            card.addView(dot, dp);
            LinearLayout text = new LinearLayout(this);
            text.setOrientation(LinearLayout.VERTICAL);
            text.addView(Ui.text(this, pc.name, 18, pc.online == Boolean.FALSE ? Ui.DIM : Ui.TEXT));
            String where = pc.bridge.isEmpty() ? pc.ip : pc.ip + T.t(" через ", " via ") + pc.bridge;
            text.addView(Ui.text(this, where + (pc.online == null ? "" : pc.online ? T.t("  •  в сети", "  •  online") : T.t("  •  не отвечает", "  •  not responding")), 14, Ui.DIM));
            card.addView(text, new LinearLayout.LayoutParams(0, -2, 1));
            card.setOnClickListener(v -> open(pc));
            card.setOnLongClickListener(v -> {
                actions(pc);
                return true;
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
            lp.topMargin = Ui.dp(this, 10);
            cards.addView(card, lp);
        }
        boolean none = !list.isEmpty();
        for (Pc pc : list) none &= pc.online == Boolean.FALSE;
        hint.setVisibility(none ? View.VISIBLE : View.GONE);
    }

    private void check() {
        ui.removeCallbacks(tick);
        if (pending > 0) return;
        List<Pc> all = new ArrayList<>(list);
        pending = all.size();
        for (Pc pc : all) pool.execute(() -> {
            JSONObject pong = Wire.probe(pc);
            ui.post(() -> {
                boolean changed = pc.online == null || pc.online != (pong != null);
                pc.online = pong != null;
                if (pong != null) {
                    pc.modern = pong.has("version");
                    JSONArray macs = pong.optJSONArray("macs");
                    if (macs != null && !macs.toString().equals(pc.macs.toString())) {
                        pc.macs = macs;
                        save();
                    }
                }
                // Лишняя перерисовка сбивала бы нажатие
                if (changed) show();
                if (--pending == 0) {
                    ui.removeCallbacks(tick);
                    if (hasWindowFocus()) ui.postDelayed(tick, 10_000);
                }
            });
        });
    }

    @Override
    public void onWindowFocusChanged(boolean has) {
        super.onWindowFocusChanged(has);
        if (has) check();
    }

    private void open(Pc pc) {
        try {
            startActivity(new Intent(this, ScreenActivity.class).putExtra("pc", pc.json().toString()));
        } catch (JSONException ignored) {
        }
    }

    // ------------------------------------------------------------- действия

    private void actions(Pc pc) {
        List<String> items = new ArrayList<>();
        if (pc.online != Boolean.TRUE && pc.macs.length() > 0) items.add(T.t("Включить по сети", "Wake on LAN"));
        items.add(T.t("Изменить", "Edit"));
        items.add(T.t("Пароль", "Password"));
        items.add(T.t("Удалить из списка", "Remove from list"));
        new AlertDialog.Builder(this).setTitle(pc.name).setItems(items.toArray(new String[0]), (d, i) -> {
            int n = i + 4 - items.size();
            if (n == 0) {
                wake(pc);
            } else if (n == 1) {
                edit(pc);
            } else if (n == 2) {
                Passwords.ask(this, pc.id(), pc.name, "", () -> {
                }, () -> {
                });
            } else {
                list.remove(pc);
                save();
                show();
            }
        }).show();
    }

    /** Телефон не в той сети, поэтому пакет включения рассылают включённые ПК. */
    private void wake(Pc pc) {
        List<Pc> helpers = new ArrayList<>();
        for (Pc h : list) if (h != pc && h.online == Boolean.TRUE && h.modern) helpers.add(h);
        if (helpers.isEmpty()) {
            toast(T.t("Нужен другой включённый компьютер с агентом 2.0", "Another computer with the agent has to be on"));
            return;
        }
        toast(T.t("Включаю ", "Turning on ") + pc.name + "…");
        for (Pc h : helpers) pool.execute(() -> {
            try (Socket s = Wire.open(h, 4000)) {
                java.io.DataInputStream in = new java.io.DataInputStream(s.getInputStream());
                for (int i = 0; i < pc.macs.length(); i++) {
                    Wire.write(s.getOutputStream(), Wire.msg("wol", "mac", pc.macs.optString(i)));
                    Wire.read(in);
                }
            } catch (IOException | RuntimeException ignored) {
            }
        });
    }

    private void edit(Pc pc) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int p = Ui.dp(this, 20);
        box.setPadding(p, p / 2, p, 0);
        EditText ip = new EditText(this), name = new EditText(this);
        ip.setHint(T.t("Адрес, например 100.101.102.103", "Address, for example 100.101.102.103"));
        ip.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        name.setHint(T.t("Название", "Name"));
        name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        if (pc != null) {
            ip.setText(pc.id());
            name.setText(pc.name);
        }
        box.addView(name);
        box.addView(ip);
        box.addView(Ui.text(this, T.t("Компьютер без Tailscale: его_адрес@адрес_моста", "Computer without Tailscale: its_address@bridge_address"), 13, Ui.DIM));
        AlertDialog d = new AlertDialog.Builder(this).setTitle(pc == null ? T.t("Новый компьютер", "New computer") : T.t("Компьютер", "Computer")).setView(box)
                .setPositiveButton(T.t("Сохранить", "Save"), null).setNegativeButton(T.t("Отмена", "Cancel"), null).create();
        d.setOnShowListener(x -> d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            Pc n = Pc.parse(ip.getText().toString(), name.getText().toString());
            if (n == null) {
                ip.setError(T.t("Проверьте адрес", "Check the address"));
                return;
            }
            if (pc == null) {
                list.add(n);
            } else {
                list.set(list.indexOf(pc), n);
                if (n.id().equals(pc.id())) n.macs = pc.macs;
            }
            save();
            show();
            d.dismiss();
            check();
        }));
        d.show();
    }

    private void openTailscale() {
        Intent i = getPackageManager().getLaunchIntentForPackage("com.tailscale.ipn");
        if (i == null) i = new Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=com.tailscale.ipn"));
        startActivity(i);
    }

    private void toast(String t) {
        Toast.makeText(this, t, Toast.LENGTH_LONG).show();
    }
}
