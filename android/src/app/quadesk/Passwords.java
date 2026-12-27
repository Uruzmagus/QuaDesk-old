package app.quadesk;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.text.InputType;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;

/** Пароли компьютеров. Лежат в закрытой папке приложения, в резервные копии не попадают. */
final class Passwords {
    private static final String ANY = "*";

    private Passwords() {
    }

    static void init(Context c) {
        SharedPreferences p = c.getApplicationContext().getSharedPreferences("passwords", Context.MODE_PRIVATE);
        Auth.store = id -> p.getString(id, p.getString(ANY, ""));
    }

    /** why - почему спрашиваем. done вызывается только после «Сохранить». */
    static AlertDialog ask(Activity a, String id, String name, String why, Runnable done, Runnable cancel) {
        SharedPreferences p = a.getSharedPreferences("passwords", Context.MODE_PRIVATE);
        LinearLayout box = new LinearLayout(a);
        box.setOrientation(LinearLayout.VERTICAL);
        int m = Ui.dp(a, 20);
        box.setPadding(m, m / 2, m, 0);
        if (!why.isEmpty()) box.addView(Ui.text(a, why, 15, Ui.DIM));
        EditText field = new EditText(a);
        field.setHint(T.t("Пароль", "Password"));
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        box.addView(field);
        CheckBox all = new CheckBox(a);
        all.setText(T.t("Подходит ко всем моим компьютерам", "Use for all my computers"));
        all.setChecked(p.getString(ANY, "").isEmpty());
        box.addView(all);
        return new AlertDialog.Builder(a).setTitle(name).setView(box)
                .setPositiveButton(T.t("Сохранить", "Save"), (d, w) -> {
                    String s = field.getText().toString();
                    SharedPreferences.Editor e = p.edit();
                    if (s.isEmpty()) e.remove(id);
                    else if (all.isChecked()) e.putString(ANY, s).remove(id);
                    else e.putString(id, s);
                    e.apply();
                    done.run();
                })
                .setNegativeButton(T.t("Отмена", "Cancel"), (d, w) -> cancel.run())
                .setOnCancelListener(d -> cancel.run()).show();
    }
}
