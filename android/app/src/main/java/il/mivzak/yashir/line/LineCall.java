package il.mivzak.yashir.line;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.telecom.Call;
import android.telecom.CallAudioState;
import android.telecom.InCallService;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;

import il.mivzak.yashir.MainActivity;
import il.mivzak.yashir.R;

/**
 * In-call service used while Mivzak Yashir is (temporarily) the phone app. Taken from Maane Yashir 2.6
 * (il.kavshirim.ai.LineCall): the same call tracking and the same DTMF sender with the same timings
 * (FAST 20/15 ms, '#' and '*' 90/60 ms, 'L' prefix 150/100 ms), which the line already reads reliably.
 */
public class LineCall extends InCallService {
    private static final int NOTIF_ID = 27;
    public static Context appCtx;
    public static LineCall instance;
    public static volatile Call line;
    public static final List<Call> calls = new ArrayList<>();
    public static volatile long dialingSince = 0;
    public static volatile String lineNumber = "";
    private static final Handler ui = new Handler(Looper.getMainLooper());
    private static final ArrayDeque<Object[]> queue = new ArrayDeque<>();
    private static boolean busy = false;
    private static final int[] FAST = {20, 15};
    private static final int[] SLOW = {90, 60};
    private static final int[] LONG = {150, 100};

    private final Call.Callback callback = new Call.Callback() {
        @Override
        public void onStateChanged(Call call, int state) {
            if (call == line) LineSession.onLineState(state);
            showNotification();
        }
    };

    @Override
    public void onCallAdded(Call call) {
        instance = this;
        appCtx = getApplicationContext();
        calls.add(call);
        call.registerCallback(callback);
        int st = state(call);
        boolean outgoing = st == Call.STATE_DIALING || st == Call.STATE_CONNECTING || st == Call.STATE_SELECT_PHONE_ACCOUNT;
        if (Build.VERSION.SDK_INT >= 29 && call.getDetails() != null) outgoing = call.getDetails().getCallDirection() == Call.Details.DIRECTION_OUTGOING;
        if (outgoing && line == null && (System.currentTimeMillis() - dialingSince < 30000 || isLineNumber(numberOf(call)))) {
            line = call;
            dialingSince = 0L;
            LineSession.onLineState(state(call));
        }
        startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP));
        showNotification();
    }

    @Override
    public void onCallRemoved(Call call) {
        call.unregisterCallback(callback);
        calls.remove(call);
        if (line == call) {
            line = null;
            queue.clear();
            busy = false;
            LineSession.onLineEnded();
        }
        if (line != null && calls.size() == 1 && state(line) == Call.STATE_HOLDING) line.unhold();
        if (calls.isEmpty()) {
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null) nm.cancel(NOTIF_ID);
            final Context ctx = getApplicationContext();
            new Thread(() -> {
                try { Thread.sleep(1500L); } catch (InterruptedException ignored) {}
                if (calls.isEmpty() && dialingSince == 0) Root.restoreDialer(ctx);
            }).start();
            return;
        }
        showNotification();
    }

    @Override
    public void onCallAudioStateChanged(CallAudioState s) {}

    @Override
    public void onDestroy() {
        if (instance == this) instance = null;
        super.onDestroy();
    }

    public static int state(Call c) { return c == null ? Call.STATE_DISCONNECTED : c.getState(); }

    static String numberOf(Call c) {
        if (c == null || c.getDetails() == null || c.getDetails().getHandle() == null) return "";
        String s = c.getDetails().getHandle().getSchemeSpecificPart();
        return s == null ? "" : s;
    }

    static boolean isLineNumber(String n) {
        String a = n.replaceAll("\\D", "");
        String b = lineNumber.split(",")[0].replaceAll("\\D", "");
        return !a.isEmpty() && a.equals(b);
    }

    public static Call ringing() {
        for (Call c : calls) if (state(c) == Call.STATE_RINGING) return c;
        return null;
    }

    public static void dtmf(String digits, Runnable done) {
        queue.add(new Object[]{digits, done});
        if (!busy) next();
    }

    public static boolean sending() { return busy; }

    private static void next() {
        Object[] p = queue.poll();
        if (p == null) { busy = false; return; }
        busy = true;
        send((String) p[0], 0, (Runnable) p[1]);
    }

    private static void send(String s, int i, Runnable done) {
        Call call = line;
        if (call == null) {
            queue.clear();
            busy = false;
            if (done != null) ui.post(done);
            return;
        }
        if (i >= s.length()) {
            if (done != null) ui.post(done);
            ui.post(LineCall::next);
            return;
        }
        char ch = s.charAt(i);
        boolean longTone = ch == 'L' && i + 1 < s.length();
        if (longTone) ch = s.charAt(++i);
        final int[] t = longTone ? LONG : (ch == '#' || ch == '*') ? SLOW : FAST;
        try { call.playDtmfTone(ch); } catch (Exception ignored) {}
        final int idx = i;
        ui.postDelayed(() -> {
            try { call.stopDtmfTone(); } catch (Exception ignored) {}
            ui.postDelayed(() -> send(s, idx + 1, done), t[1]);
        }, t[0]);
    }

    public static void hangupLine() {
        Call c = line;
        if (c != null) c.disconnect();
    }

    public static boolean speakerOn() {
        LineCall lc = instance;
        CallAudioState s = lc == null ? null : lc.getCallAudioState();
        return s != null && s.getRoute() == CallAudioState.ROUTE_SPEAKER;
    }

    public static void setSpeaker(boolean on) {
        LineCall lc = instance;
        if (lc == null) return;
        // Turning the speaker off goes back to Bluetooth headphones when they are connected, not to the earpiece.
        lc.setAudioRoute(on ? CallAudioState.ROUTE_SPEAKER : (bluetoothAvailable() ? CallAudioState.ROUTE_BLUETOOTH : CallAudioState.ROUTE_WIRED_OR_EARPIECE));
    }

    /** True when Bluetooth headphones are connected and can carry the call. */
    public static boolean bluetoothAvailable() {
        LineCall lc = instance;
        CallAudioState s = lc == null ? null : lc.getCallAudioState();
        return s != null && (s.getSupportedRouteMask() & CallAudioState.ROUTE_BLUETOOTH) != 0;
    }

    /** Sends the call's sound to the Bluetooth headphones. False when none are connected. */
    public static boolean routeToBluetooth() {
        LineCall lc = instance;
        if (lc == null || !bluetoothAvailable()) return false;
        lc.setAudioRoute(CallAudioState.ROUTE_BLUETOOTH);
        return true;
    }

    private void showNotification() {
        try {
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm == null || calls.isEmpty()) return;
            if (nm.getNotificationChannel("call") == null) {
                NotificationChannel ch = new NotificationChannel("call", "שיחה פעילה", NotificationManager.IMPORTANCE_LOW);
                ch.setShowBadge(false);
                nm.createNotificationChannel(ch);
            }
            PendingIntent pi = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class),
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            Call r = ringing();
            nm.notify(NOTIF_ID, new Notification.Builder(this, "call").setSmallIcon(R.drawable.ic_notify)
                    .setContentTitle(r != null ? "שיחה נכנסת" : "מבזק ישיר · מקבל מהדורה")
                    .setContentText(r != null ? numberOf(r) : "לחצו כדי לחזור למסך הקבלה")
                    .setContentIntent(pi).setOngoing(true).setCategory(Notification.CATEGORY_CALL).setColor(0xFF16304E).build());
        } catch (Exception ignored) {}
    }
}
