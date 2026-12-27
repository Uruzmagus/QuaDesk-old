package app.quadesk;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.Locale;

public final class ScreenActivity extends Activity implements Link.Listener, RemoteView.Input, Keys.Out {
    // Название, кадров/с, качество, ширина
    private static final Object[][] QUALITY = {
            {T.t("Экономное", "Low"), 15, 50, 960}, {T.t("Обычное", "Normal"), 30, 70, 1600}, {T.t("Чёткое", "Sharp"), 60, 84, 1920}};
    private static final String RU = "йцукенгшщзхъфывапролджэячсмитьбю", EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,.";

    private Pc pc;
    private Link link;
    private android.app.AlertDialog ask;
    private RemoteView view;
    private Keys keys;
    private TextView message;
    private LinearLayout buttons, root;
    private HorizontalScrollView row;
    private TextView ctrl, alt;
    private SharedPreferences prefs;
    private int quality, monitor = 1;
    private volatile int monitors = 1;
    private boolean pad, audioOn, audioCan, keyboard;
    private final Sound sound = new Sound();
    private long backAt;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        try {
            pc = Pc.from(new JSONObject(getIntent().getStringExtra("pc")));
        } catch (JSONException | NullPointerException e) {
            finish();
            return;
        }
        prefs = getSharedPreferences("app", MODE_PRIVATE);
        quality = Math.min(QUALITY.length - 1, prefs.getInt("quality", 1));
        pad = prefs.getBoolean("pad", false);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        if (Build.VERSION.SDK_INT >= 28) {
            WindowManager.LayoutParams p = getWindow().getAttributes();
            p.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(p);
        }

        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(0xFF000000);
        FrameLayout stage = new FrameLayout(this);
        root.addView(stage, new LinearLayout.LayoutParams(-1, 0, 1));
        keys = new Keys(this, this);
        stage.addView(keys, new FrameLayout.LayoutParams(Ui.dp(this, 40), Ui.dp(this, 40), Gravity.BOTTOM));
        view = new RemoteView(this, this);
        view.setPadMode(pad);
        stage.addView(view, new FrameLayout.LayoutParams(-1, -1));
        message = Ui.text(this, "", 16, Ui.TEXT);
        message.setGravity(Gravity.CENTER);
        message.setPadding(Ui.dp(this, 20), Ui.dp(this, 14), Ui.dp(this, 20), Ui.dp(this, 14));
        message.setBackground(Ui.shape(this, 0xE6161B22, Ui.EDGE, 12));
        FrameLayout.LayoutParams mp = new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER);
        mp.setMargins(Ui.dp(this, 24), 0, Ui.dp(this, 24), 0);
        stage.addView(message, mp);
        buttons = new LinearLayout(this);
        buttons.addView(round("⌨", T.t("Клавиатура", "Keyboard"), v -> toggleKeyboard()));
        buttons.addView(round("⋯", T.t("Меню", "Menu"), this::menu));
        stage.addView(buttons);
        row = keyRow();
        row.setVisibility(View.GONE);
        root.addView(row, new LinearLayout.LayoutParams(-1, -2));
        setContentView(root);
        placeButtons();

        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(false);
        root.setOnApplyWindowInsetsListener((v, in) -> {
            int bottom = Build.VERSION.SDK_INT >= 30 ? in.getInsets(WindowInsets.Type.ime()).bottom
                    : in.getSystemWindowInsetBottom();
            keyboard = bottom > Ui.dp(this, 120);
            v.setPadding(0, 0, 0, keyboard ? bottom : 0);
            row.setVisibility(keyboard ? View.VISIBLE : View.GONE);
            if (!keyboard) releaseSticky();
            return in;
        });
        hideBars();
    }

    // ------------------------------------------------------------- соединение

    @Override
    protected void onStart() {
        super.onStart();
        if (pc == null) return;
        Passwords.init(this);
        Object[] q = QUALITY[quality];
        link = new Link(pc, this, (int) q[1], (int) q[2], (int) q[3]);
        if (monitor > 1) link.configure((int) q[1], (int) q[2], (int) q[3], monitor);
        if (audioOn) link.setAudio(true);
        link.start();
    }

    @Override
    protected void onStop() {
        super.onStop();
        if (link != null) link.stop();
        closeAsk();
        link = null;
        sound.release();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (view != null) view.close();
    }

    @Override
    public void onState(boolean connected, String text) {
        runOnUiThread(() -> {
            if (connected) view.reset();
            message.setText(pc.name + "\n" + text);
            message.setVisibility(connected ? View.GONE : View.VISIBLE);
        });
    }

    @Override
    public void onPong(JSONObject pong) {
        monitors = pong.optInt("monitors_count", 1);
        String features = String.valueOf(pong.optJSONArray("features"));
        runOnUiThread(() -> audioCan = features.contains("\"audio\""));
    }

    @Override
    public boolean onFrame(JSONObject head, byte[] data) {
        monitors = head.optInt("monitors_count", 1);
        return view.frame(head, data);
    }

    @Override
    public void onCursor(int x, int y) {
        view.cursor(x, y);
    }

    @Override
    public void onAudio(byte[] opus) {
        sound.play(opus);
    }

    @Override
    public void onPassword(String id, String why) {
        runOnUiThread(() -> {
            Link mine = link;
            if (mine == null || isFinishing()) return;
            closeAsk();
            String name = id.equals(pc.id()) ? pc.name : id;
            ask = Passwords.ask(this, id, name, why, mine::retry, this::finish);
        });
    }

    private void closeAsk() {
        if (ask != null) ask.dismiss();
        ask = null;
    }

    @Override
    public void onError(String text) {
        toast(text);
    }

    // ------------------------------------------------------------------ ввод

    @Override
    public void mouse(String action, int x, int y, String button) {
        if (link != null) link.mouse(action, x, y, button);
    }

    @Override
    public void wheel(int x, int y, int dy, int dx) {
        if (link != null) link.wheel(x, y, dy, dx);
    }

    @Override
    public void text(String s) {
        if (link == null) return;
        if (!ctrl.isSelected() && !alt.isSelected()) {
            link.text(s);
            return;
        }
        // Ctrl+С русской раскладки должен сработать как Ctrl+C
        String k = s.substring(0, 1).toLowerCase(Locale.ROOT);
        int i = RU.indexOf(k);
        k = i >= 0 ? EN.substring(i, i + 1) : k;
        if (k.matches("[a-z0-9]")) sticky(k);
        else link.text(s);
        releaseSticky();
    }

    @Override
    public void key(String name) {
        if (link == null) return;
        if (ctrl.isSelected() || alt.isSelected()) sticky(name);
        else link.key(name);
        releaseSticky();
    }

    private void sticky(String k) {
        if (ctrl.isSelected() && alt.isSelected()) link.combo("ctrl", "alt", k);
        else link.combo(ctrl.isSelected() ? "ctrl" : "alt", k);
    }

    private void releaseSticky() {
        for (TextView t : new TextView[]{ctrl, alt}) {
            t.setSelected(false);
            t.setBackground(Ui.button(this, 0xFF21262D, Ui.EDGE, 8));
        }
    }

    private void toggleKeyboard() {
        InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        if (keyboard) {
            imm.hideSoftInputFromWindow(keys.getWindowToken(), 0);
        } else {
            keys.clear();
            keys.requestFocus();
            imm.showSoftInput(keys, 0);
        }
    }

    // ------------------------------------------------------------- кнопки

    private TextView round(String text, String name, View.OnClickListener click) {
        TextView b = Ui.text(this, text, 20, Ui.TEXT);
        b.setGravity(Gravity.CENTER);
        b.setContentDescription(name);
        b.setBackground(Ui.button(this, 0xB321262D, Ui.EDGE, 24));
        b.setOnClickListener(click);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(Ui.dp(this, 48), Ui.dp(this, 48));
        int m = Ui.dp(this, 6);
        p.setMargins(m, m, m, m);
        b.setLayoutParams(p);
        return b;
    }

    /** Кнопки стоят там, где картинка 16:9 оставляет пустое место. */
    private void placeButtons() {
        boolean wide = getResources().getConfiguration().orientation == Configuration.ORIENTATION_LANDSCAPE;
        buttons.setOrientation(wide ? LinearLayout.VERTICAL : LinearLayout.HORIZONTAL);
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(-2, -2,
                wide ? Gravity.END | Gravity.CENTER_VERTICAL : Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        p.bottomMargin = wide ? 0 : Ui.dp(this, 14);
        buttons.setLayoutParams(p);
    }

    private HorizontalScrollView keyRow() {
        LinearLayout line = new LinearLayout(this);
        int pad = Ui.dp(this, 4);
        line.setPadding(pad, pad, pad, pad);
        String[][] list = {{"Esc", "escape"}, {"Tab", "tab"}, {"Ctrl", ""}, {"Alt", ""}, {"Win", "win"}, {"←", "left"},
                {"↑", "up"}, {"↓", "down"}, {"→", "right"}, {"Del", "delete"}, {"Home", "home"}, {"End", "end"},
                {"PgUp", "pageup"}, {"PgDn", "pagedown"}, {"F5", "f5"}};
        for (String[] k : list) {
            TextView b = Ui.text(this, k[0], 15, Ui.TEXT);
            b.setGravity(Gravity.CENTER);
            b.setMinWidth(Ui.dp(this, 46));
            b.setPadding(Ui.dp(this, 10), 0, Ui.dp(this, 10), 0);
            b.setBackground(Ui.button(this, 0xFF21262D, Ui.EDGE, 8));
            if (k[1].isEmpty()) {
                if (k[0].equals("Ctrl")) ctrl = b;
                else alt = b;
                b.setOnClickListener(v -> {
                    v.setSelected(!v.isSelected());
                    v.setBackground(Ui.button(this, v.isSelected() ? Ui.BLUE : 0xFF21262D, Ui.EDGE, 8));
                });
            } else {
                b.setOnClickListener(v -> key(k[1]));
            }
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-2, Ui.dp(this, 40));
            p.setMargins(pad / 2, 0, pad / 2, 0);
            line.addView(b, p);
        }
        HorizontalScrollView s = new HorizontalScrollView(this);
        s.setHorizontalScrollBarEnabled(false);
        s.setBackgroundColor(Ui.CARD);
        s.addView(line);
        return s;
    }

    private void menu(View anchor) {
        PopupMenu m = new PopupMenu(this, anchor);
        android.view.Menu menu = m.getMenu();
        menu.add(T.t("Тачпад", "Touchpad")).setCheckable(true).setChecked(pad).setOnMenuItemClickListener(i -> {
            pad = !pad;
            prefs.edit().putBoolean("pad", pad).apply();
            view.setPadMode(pad);
            toast(pad ? T.t("Палец двигает курсор, тап щёлкает там, где курсор", "Your finger moves the cursor, a tap clicks where the cursor is") : T.t("Тап щёлкает там, где коснулись", "A tap clicks where you touch"));
            return true;
        });
        android.view.SubMenu q = menu.addSubMenu(T.t("Качество", "Quality"));
        for (int i = 0; i < QUALITY.length; i++) {
            final int n = i;
            q.add(1, i, i, (String) QUALITY[i][0]).setChecked(i == quality).setOnMenuItemClickListener(x -> {
                quality = n;
                prefs.edit().putInt("quality", n).apply();
                configure();
                return true;
            });
        }
        q.setGroupCheckable(1, true, true);
        if (monitors > 1) {
            android.view.SubMenu s = menu.addSubMenu(T.t("Монитор", "Monitor"));
            for (int i = 1; i <= monitors; i++) {
                final int n = i;
                s.add(2, i, i, T.t("Монитор ", "Monitor ") + i).setChecked(i == monitor).setOnMenuItemClickListener(x -> {
                    monitor = n;
                    configure();
                    return true;
                });
            }
            s.setGroupCheckable(2, true, true);
        }
        if (audioCan) menu.add(T.t("Звук", "Sound")).setCheckable(true).setChecked(audioOn).setOnMenuItemClickListener(i -> {
            audioOn = !audioOn;
            if (link != null) link.setAudio(audioOn);
            if (!audioOn) sound.release();
            return true;
        });
        android.view.SubMenu k = menu.addSubMenu(T.t("Клавиши", "Keys"));
        combo(k, "Ctrl+Alt+Del", "ctrl", "alt", "delete");
        combo(k, T.t("Диспетчер задач", "Task Manager"), "ctrl", "shift", "escape");
        combo(k, T.t("Рабочий стол", "Show desktop"), "win", "d");
        combo(k, "Alt+Tab", "alt", "tab");
        combo(k, T.t("Закрыть окно (Alt+F4)", "Close window (Alt+F4)"), "alt", "f4");
        combo(k, T.t("Копировать", "Copy"), "ctrl", "c");
        combo(k, T.t("Вставить", "Paste"), "ctrl", "v");
        menu.add(T.t("Вставить текст из телефона", "Paste text from phone")).setOnMenuItemClickListener(i -> {
            ClipData clip = ((ClipboardManager) getSystemService(CLIPBOARD_SERVICE)).getPrimaryClip();
            CharSequence t = clip == null || clip.getItemCount() == 0 ? "" : clip.getItemAt(0).coerceToText(this);
            if (t.length() == 0) toast(T.t("Буфер обмена телефона пуст", "The phone clipboard is empty"));
            else if (link != null) paste(t.toString());
            return true;
        });
        menu.add(T.t("Отключиться", "Disconnect")).setOnMenuItemClickListener(i -> {
            finish();
            return true;
        });
        m.show();
    }

    private void paste(String t) {
        String[] lines = t.replace("\r", "").split("\n", -1);
        for (int i = 0; i < lines.length; i++) {
            if (i > 0) link.key("enter");
            if (!lines[i].isEmpty()) link.text(lines[i]);
        }
    }

    private void combo(android.view.SubMenu k, String title, String... c) {
        k.add(title).setOnMenuItemClickListener(i -> {
            if (link != null) link.combo(c);
            return true;
        });
    }

    private void configure() {
        Object[] q = QUALITY[quality];
        if (link != null) link.configure((int) q[1], (int) q[2], (int) q[3], monitor);
    }

    // ---------------------------------------------------------------- окно

    @Override
    public void onBackPressed() {
        if (System.currentTimeMillis() - backAt < 2500) {
            finish();
            return;
        }
        backAt = System.currentTimeMillis();
        toast(T.t("Ещё раз «Назад», чтобы отключиться", "Press Back again to disconnect"));
    }

    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        placeButtons();
    }

    @Override
    public void onWindowFocusChanged(boolean has) {
        super.onWindowFocusChanged(has);
        if (has) hideBars();
    }

    private void hideBars() {
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController c = getWindow().getInsetsController();
            if (c == null) return;
            c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            c.hide(WindowInsets.Type.systemBars());
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                    | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        }
    }

    private void toast(String t) {
        runOnUiThread(() -> Toast.makeText(this, t, Toast.LENGTH_SHORT).show());
    }
}
