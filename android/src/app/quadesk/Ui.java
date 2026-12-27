package app.quadesk;

import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.view.View;
import android.view.WindowInsets;
import android.widget.TextView;

final class Ui {
    static final int BG = 0xFF0D1117, CARD = 0xFF161B22, EDGE = 0xFF30363D, TEXT = 0xFFE6EDF3, DIM = 0xFF8B949E,
            GREEN = 0xFF3FB950, RED = 0xFFF85149, BLUE = 0xFF1F6FEB;

    private Ui() {
    }

    static int dp(Context c, float v) {
        return Math.round(v * c.getResources().getDisplayMetrics().density);
    }

    static Drawable shape(Context c, int fill, int edge, float radius) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(fill);
        g.setCornerRadius(dp(c, radius));
        if (edge != 0) g.setStroke(dp(c, 1), edge);
        return g;
    }

    static Drawable button(Context c, int fill, int edge, float radius) {
        return new RippleDrawable(ColorStateList.valueOf(0x40FFFFFF), shape(c, fill, edge, radius), null);
    }

    static TextView text(Context c, String s, float size, int color) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(size);
        t.setTextColor(color);
        return t;
    }

    /** Отступы системных панелей и клавиатуры. ime - учитывать только клавиатуру. */
    static void insets(View v, boolean ime) {
        v.setOnApplyWindowInsetsListener((view, in) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets b = in.getInsets(ime ? WindowInsets.Type.ime()
                        : WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                view.setPadding(b.left, b.top, b.right, b.bottom);
            } else if (ime) {
                int bottom = in.getSystemWindowInsetBottom();
                view.setPadding(0, 0, 0, bottom > dp(view.getContext(), 120) ? bottom : 0);
            } else {
                view.setPadding(in.getSystemWindowInsetLeft(), in.getSystemWindowInsetTop(),
                        in.getSystemWindowInsetRight(), in.getSystemWindowInsetBottom());
            }
            return in;
        });
    }
}
