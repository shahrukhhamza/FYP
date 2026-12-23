package pk.camguard.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.HashSet;
import java.util.Iterator;
import java.util.Set;

/**
 * Keeps asking the server for new alerts while someone is signed in, so the phone rings with the app closed or the screen locked.
 * A guard's alert rings like an alarm until it is answered. Administrators and operators get one notification for each new alert.
 */
public class AlertService extends Service {
    private static final String ON = "on_duty", RING = "alarm", NEWS = "news";
    private static final int ONGOING = 1, LOST = 2, OUT = 3, BASE = 1000;
    private static final long[] BUZZ = {0, 700, 300, 700, 300, 900};
    private static volatile boolean running;
    private volatile boolean stop; private Thread loop; private PowerManager.WakeLock awake; private WifiManager.WifiLock wifi;
    private final Set<Integer> ringing = new HashSet<>(); private Set<Integer> known; private String line = ""; private boolean shown;

    static void start(Context c) {
        if (running) return;
        try { Intent i = new Intent(c, AlertService.class); if (Build.VERSION.SDK_INT >= 26) c.startForegroundService(i); else c.startService(i); }
        catch (RuntimeException e) { Log.w("CamGuard", "alerts not started", e); }         // Android refused from the background; the next open starts it
    }

    static Intent ack(Context c, int id) { return new Intent(c, AlertService.class).setAction("ack").putExtra("id", id); }

    static Intent page(Context c) { return new Intent(c, MainActivity.class).putExtra("path", "/staff#now").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK); }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public void onCreate() {
        super.onCreate(); running = true; channels();
        line = "Connecting to CamGuard"; Notification n = ongoing();
        if (Build.VERSION.SDK_INT >= 34) startForeground(ONGOING, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE); else startForeground(ONGOING, n);
        awake = ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "camguard:alerts"); awake.acquire();
        wifi = ((WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE)).createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "camguard:alerts"); wifi.acquire();
        loop = new Thread("alerts") { @Override public void run() { watch(); } }; loop.start();
    }

    @Override public int onStartCommand(Intent i, int f, int sid) {
        if (i != null && "ack".equals(i.getAction())) { final int id = i.getIntExtra("id", 0); new Thread() { @Override public void run() { answer(id); } }.start(); }
        return START_STICKY;
    }

    @Override public void onDestroy() {
        stop = true; running = false; loop.interrupt();
        synchronized (this) { for (int id : ringing) { nm().cancel(BASE + id); AlarmActivity.over(id); } ringing.clear(); }
        nm().cancel(LOST); if (awake.isHeld()) awake.release(); if (wifi.isHeld()) wifi.release();
        super.onDestroy();
    }

    // ---------- asking the server ----------
    private void watch() {
        int misses = 0; boolean guard = true;
        while (!stop) {
            try {
                Server.Reply r = Server.get(this, guard ? "/api/my/tasks" : "/api/state");
                if (stop) return;
                if (r.code == 401) { signedOut(); return; }
                if (r.code == 403 && !guard) { guard = true; known = null; continue; }           // switched to a guard profile
                if (r.code != 200) throw new java.io.IOException("server said " + r.code);
                JSONObject j = new JSONObject(r.body);
                if (misses >= 5) nm().cancel(LOST);
                misses = 0;
                if (guard && !"guard".equals(j.optString("role"))) { guard = false; continue; }
                if (guard) guardAlerts(j); else roomAlerts(j);
            } catch (Exception e) {
                if (stop) return;
                misses++; Log.i("CamGuard", "no answer " + misses + ": " + e);
                if (misses == 5) { say("No connection to CamGuard"); lost(); }
            }
            try { Thread.sleep(misses > 20 ? 15000 : guard ? 4000 : 8000); } catch (InterruptedException e) { return; }
        }
    }

    private void guardAlerts(JSONObject j) {
        JSONObject g = j.optJSONObject("guard"); String st = g == null ? "" : g.optString("status", "On shift");
        say(g == null ? "This account has no guard profile, so no alerts are sent to it" : st.equals("On shift") || st.isEmpty() ? "On shift. This phone rings for alerts" : st);
        JSONArray a = j.optJSONArray("active"); Set<Integer> waiting = new HashSet<>();
        synchronized (this) {
            for (int k = 0; a != null && k < a.length(); k++) {
                JSONObject i = a.optJSONObject(k); JSONObject r = i == null ? null : i.optJSONObject("response");
                if (r == null || !"dispatched".equals(r.optString("stage"))) continue;
                int id = i.optInt("id"); waiting.add(id);
                if (!ringing.contains(id) && !MainActivity.visible && nm().areNotificationsEnabled()) { ring(id, i.optString("title", "Alert"), i.optString("cam_name")); ringing.add(id); }
            }
            for (Iterator<Integer> it = ringing.iterator(); it.hasNext(); ) { int id = it.next(); if (!waiting.contains(id)) { nm().cancel(BASE + id); AlarmActivity.over(id); it.remove(); } }
        }
    }

    private void roomAlerts(JSONObject j) {
        say("Signed in. New alerts show here");
        JSONArray a = j.optJSONArray("incidents"); Set<Integer> now = new HashSet<>();
        for (int k = 0; a != null && k < a.length(); k++) {
            JSONObject i = a.optJSONObject(k); if (i == null) continue;
            int id = i.optInt("id"); now.add(id);
            if (known == null || known.contains(id) || MainActivity.visible || !"pending_confirm".equals(i.optString("status"))) continue;
            Notification.Builder b = builder(NEWS).setContentTitle(i.optString("title", "New alert")).setContentText(i.optString("cam_name")).setAutoCancel(true).setCategory(Notification.CATEGORY_MESSAGE)
                    .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE));
            if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
            nm().notify(BASE + id, b.build());
        }
        known = now;
    }

    private void answer(int id) {
        boolean ok = false;
        for (int k = 0; k < 3 && !ok; k++) try { ok = Server.post(this, "/api/incident/" + id + "/stage", "stage", "acknowledged").code == 200; } catch (Exception e) { Log.i("CamGuard", "answer not sent: " + e); }
        synchronized (this) {
            nm().cancel(BASE + id); AlarmActivity.over(id);
            if (!ok) ringing.remove(id);                    // the control room does not know yet: ring again
        }
    }

    // ---------- notifications ----------
    private NotificationManager nm() { return (NotificationManager) getSystemService(NOTIFICATION_SERVICE); }

    private void channels() {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationChannel on = new NotificationChannel(ON, "Connected to CamGuard", NotificationManager.IMPORTANCE_LOW); on.setShowBadge(false);
        NotificationChannel ring = new NotificationChannel(RING, "Alerts for you (rings)", NotificationManager.IMPORTANCE_HIGH);
        ring.setSound(sound(), alarm()); ring.enableVibration(true); ring.setVibrationPattern(BUZZ); ring.setLockscreenVisibility(Notification.VISIBILITY_PUBLIC); ring.setBypassDnd(true);
        NotificationChannel news = new NotificationChannel(NEWS, "New alerts and connection problems", NotificationManager.IMPORTANCE_HIGH); news.enableVibration(true);
        nm().createNotificationChannel(on); nm().createNotificationChannel(ring); nm().createNotificationChannel(news);
    }

    private static android.net.Uri sound() { android.net.Uri u = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM); return u != null ? u : RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE); }

    private static AudioAttributes alarm() { return new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build(); }

    @SuppressWarnings("deprecation")
    private Notification.Builder builder(String channel) {
        Notification.Builder b = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, channel) : new Notification.Builder(this);
        return b.setSmallIcon(R.drawable.ic_shield).setColor(0xFFF5A631).setGroup(channel);       // an alert is never folded together with the quiet "on shift" line
    }

    private Notification ongoing() {
        Notification.Builder b = builder(ON).setContentTitle("CamGuard").setContentText(line).setOngoing(true).setShowWhen(false)
                .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE));
        if (Build.VERSION.SDK_INT >= 31) b.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        return b.build();
    }

    private void say(String text) {
        boolean can = nm().areNotificationsEnabled();              // allowed after the service started: what was hidden until now must be shown
        if (!text.equals(line) || can && !shown) { line = text; nm().notify(ONGOING, ongoing()); }
        shown = can;
    }

    private void ring(int id, String title, String place) {
        int pf = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;
        Intent full = new Intent(this, AlarmActivity.class).putExtra("id", id).putExtra("title", title).putExtra("place", place).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        Notification.Builder b = builder(RING).setContentTitle(title).setContentText(place).setCategory(Notification.CATEGORY_ALARM).setVisibility(Notification.VISIBILITY_PUBLIC).setOngoing(true)
                .setContentIntent(PendingIntent.getActivity(this, BASE + id, page(this), pf))
                .setFullScreenIntent(PendingIntent.getActivity(this, BASE + id, full, pf), true)
                .addAction(new Notification.Action.Builder(null, "I'm on my way", PendingIntent.getService(this, BASE + id, ack(this, id), pf)).build());
        if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_MAX).setSound(sound(), alarm()).setVibrate(BUZZ);
        Notification n = b.build(); n.flags |= Notification.FLAG_INSISTENT;             // repeats until it is answered
        nm().notify(BASE + id, n);
    }

    private void lost() {
        notice(LOST, "No connection to CamGuard", "New alerts cannot reach this phone. Use the radio until it is back.");
    }

    private void signedOut() {
        if (!MainActivity.visible) notice(OUT, "Signed out of CamGuard", "Alerts no longer reach this phone. Open the app and sign in.");
        stopSelf();
    }

    private void notice(int id, String title, String text) {
        Notification.Builder b = builder(NEWS).setContentTitle(title).setContentText(text).setStyle(new Notification.BigTextStyle().bigText(text)).setAutoCancel(true)
                .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE));
        if (Build.VERSION.SDK_INT < 26) b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
        nm().notify(id, b.build());
    }
}
