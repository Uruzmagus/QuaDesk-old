package app.quadesk;

import java.util.Locale;

/** Русский текст на русском телефоне, иначе английский. */
final class T {
    static final boolean RU = isRu(Locale.getDefault().getLanguage());

    private T() {
    }

    static boolean isRu(String lang) {
        return lang.equals("ru") || lang.equals("be");
    }

    static String t(String ru, String en) {
        return RU ? ru : en;
    }
}
