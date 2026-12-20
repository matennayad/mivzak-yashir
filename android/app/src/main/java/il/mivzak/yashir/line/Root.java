package il.mivzak.yashir.line;

import android.content.Context;
import android.content.SharedPreferences;
import android.telecom.TelecomManager;
import android.util.Log;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.util.concurrent.TimeUnit;

/**
 * Root helpers, taken from Maane Yashir 2.6 (il.kavshirim.ai.Root): become the default phone app only for the
 * line call, silence the keypad tone, and restore both afterwards. State is kept in this app's own preferences
 * (separate from Maane Yashir).
 */
public final class Root {
    /** Our own packages: never remembered as "the original dialer" to restore. */
    private static final String[] OURS = {"il.mivzak.yashir", "il.kavshirim.ai", "il.kavshirim.app", "il.kavshirim.calldoc"};
    private static final String TAG = "Mivzak";

    private Root() {}

    static SharedPreferences sp(Context c) { return c.getSharedPreferences("line_state", Context.MODE_PRIVATE); }

    public static String run(String cmd) {
        try {
            Process p = Runtime.getRuntime().exec(new String[]{"su", "-c", cmd});
            BufferedReader r = new BufferedReader(new InputStreamReader(p.getInputStream()));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = r.readLine()) != null) sb.append(line).append('\n');
            if (!p.waitFor(20L, TimeUnit.SECONDS)) { p.destroy(); return null; }
            if (p.exitValue() != 0) { Log.w(TAG, "root cmd failed (" + p.exitValue() + ")"); return null; }
            return sb.toString().trim();
        } catch (Exception e) {
            Log.w(TAG, "root error: " + e);
            return null;
        }
    }

    public static boolean check() {
        String r = run("id");
        return r != null && r.contains("uid=0");
    }

    public static String currentDialer(Context c) {
        TelecomManager tm = (TelecomManager) c.getSystemService(Context.TELECOM_SERVICE);
        String d = tm != null ? tm.getDefaultDialerPackage() : null;
        return d == null ? "" : d;
    }

    public static boolean isOurDialer(Context c) { return c.getPackageName().equals(currentDialer(c)); }

    private static boolean ours(String p) {
        for (String o : OURS) if (o.equals(p)) return true;
        return false;
    }

    /** null = ok, otherwise a Hebrew error message. */
    public static String becomeDialer(Context c) {
        String pkg = c.getPackageName();
        String cur = currentDialer(c);
        if (!cur.isEmpty() && !ours(cur)) sp(c).edit().putString("orig_dialer", cur).apply();
        StringBuilder sb = new StringBuilder();
        for (String perm : new String[]{"android.permission.CALL_PHONE", "android.permission.POST_NOTIFICATIONS", "android.permission.RECORD_AUDIO"}) {
            if (c.checkSelfPermission(perm) != 0) {
                if (sb.length() > 0) sb.append("; ");
                sb.append("pm grant ").append(pkg).append(' ').append(perm);
            }
        }
        if (sb.length() > 0 && run(sb.toString()) == null && !check()) return "אין הרשאת רוט. יש לאשר את מבזק ישיר באפליקציית Magisk.";
        if (cur.equals(pkg)) return null;
        if (run("cmd role add-role-holder android.app.role.DIALER " + pkg + " 0") == null && !check())
            return "אין הרשאת רוט. יש לאשר את מבזק ישיר באפליקציית Magisk.";
        for (int i = 0; i < 20; i++) {
            if (isOurDialer(c)) return null;
            try { Thread.sleep(150L); } catch (InterruptedException ignored) {}
        }
        return isOurDialer(c) ? null : "לא הצלחתי להפוך זמנית לאפליקציית הטלפון.";
    }

    public static void silenceDtmfTone(Context c) {
        String r = run("settings get system dtmf_tone");
        if (r == null) return;
        String t = r.trim();
        if ("0".equals(t)) return;
        if (sp(c).getInt("saved_dtmf_tone", -1) < 0)
            sp(c).edit().putInt("saved_dtmf_tone", ("null".equals(t) || t.isEmpty()) ? 1 : parse(t)).apply();
        run("settings put system dtmf_tone 0");
    }

    public static void restoreDtmfTone(Context c) {
        int v = sp(c).getInt("saved_dtmf_tone", -1);
        if (v >= 0 && run("settings put system dtmf_tone " + v) != null) sp(c).edit().putInt("saved_dtmf_tone", -1).apply();
    }

    private static int parse(String s) {
        try { return Integer.parseInt(s); } catch (Exception e) { return 1; }
    }

    public static void restoreDialer(Context c) {
        String orig = sp(c).getString("orig_dialer", "");
        if (!orig.isEmpty() && isOurDialer(c)) run("cmd role add-role-holder android.app.role.DIALER " + orig + " 0");
    }
}
