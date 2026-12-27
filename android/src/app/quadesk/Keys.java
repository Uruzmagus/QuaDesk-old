package app.quadesk;

import android.content.Context;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.KeyEvent;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;

/** Невидимое поле ввода: переводит изменения текста в нажатия на ПК, поэтому работают любые клавиатуры. */
final class Keys extends EditText {
    interface Out {
        void text(String s);

        void key(String name);
    }

    private static final String PAD = "        ";   // запас, чтобы телефон мог стирать
    private final Out out;
    private String old = PAD;
    private boolean own;

    Keys(Context c, Out out) {
        super(c);
        this.out = out;
        setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE
                | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_FLAG_NO_FULLSCREEN | EditorInfo.IME_ACTION_NONE);
        setAlpha(0.01f);
        setBackground(null);
        setCursorVisible(false);
        clear();
        addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {
            }

            @Override
            public void onTextChanged(CharSequence s, int a, int b, int c) {
            }

            @Override
            public void afterTextChanged(Editable e) {
                if (own) return;
                apply(e.toString());
                // Пока слово набирается, поле не трогаем, иначе клавиатура собьётся
                boolean composing = android.view.inputmethod.BaseInputConnection.getComposingSpanStart(e) >= 0;
                if (!composing && (e.length() > 80 || e.length() < 4 || old.indexOf('\n') >= 0)) clear();
            }
        });
    }

    private void apply(String now) {
        int i = 0, max = Math.min(old.length(), now.length());
        while (i < max && old.charAt(i) == now.charAt(i)) i++;
        // Не режем пару символов эмодзи
        if (i > 0 && Character.isHighSurrogate(now.charAt(i - 1))) i--;
        for (int k = old.codePointCount(i, old.length()); k > 0; k--) out.key("backspace");
        String add = now.substring(i);
        old = now;
        int from = 0;
        for (int k = 0; k <= add.length(); k++) {
            if (k < add.length() && add.charAt(k) != '\n') continue;
            if (k > from) out.text(add.substring(from, k));
            if (k < add.length()) out.key("enter");
            from = k + 1;
        }
    }

    void clear() {
        own = true;
        setText(PAD);
        setSelection(PAD.length());
        old = PAD;
        own = false;
    }

    @Override
    protected void onSelectionChanged(int a, int b) {
        super.onSelectionChanged(a, b);
        // Печатаем всегда в конец
        if (!own && old != null && getText() != null && b != getText().length()) setSelection(getText().length());
    }

    /** Клавиши внешней клавиатуры и стрелки. */
    @Override
    public boolean onKeyDown(int code, KeyEvent e) {
        String k = name(code);
        if (k == null) return super.onKeyDown(code, e);
        out.key(k);
        return true;
    }

    static String name(int code) {
        switch (code) {
            case KeyEvent.KEYCODE_DPAD_UP: return "up";
            case KeyEvent.KEYCODE_DPAD_DOWN: return "down";
            case KeyEvent.KEYCODE_DPAD_LEFT: return "left";
            case KeyEvent.KEYCODE_DPAD_RIGHT: return "right";
            case KeyEvent.KEYCODE_ESCAPE: return "escape";
            case KeyEvent.KEYCODE_TAB: return "tab";
            case KeyEvent.KEYCODE_FORWARD_DEL: return "delete";
            case KeyEvent.KEYCODE_MOVE_HOME: return "home";
            case KeyEvent.KEYCODE_MOVE_END: return "end";
            case KeyEvent.KEYCODE_PAGE_UP: return "pageup";
            case KeyEvent.KEYCODE_PAGE_DOWN: return "pagedown";
            default: return null;
        }
    }
}
