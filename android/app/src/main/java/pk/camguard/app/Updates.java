package pk.camguard.app;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONObject;

/**
 * Reads android/release/app.json from the project's GitHub page: the address of the hosted CamGuard server and the newest app version.
 * Changing that one file moves every installed app to a new server address, or offers everyone the new APK.
 */
final class Updates {
    private Updates() { }

    private static final String HOST = "https://raw.githubusercontent.com", PATH = "/shahrukhhamza/FYP/android-app/android/release/app.json";

    static final class Info { String server = "", name = "", apk = ""; int version; }

    /** Null when GitHub cannot be reached or the file is not usable. Not for the main thread. */
    static Info fetch() {
        try {
            Server.Reply r = Server.open(HOST, PATH, 8000);
            if (r.code != 200) return null;
            JSONObject j = new JSONObject(r.body); Info i = new Info();
            String s = j.optString("server").trim().replaceAll("/+$", "");
            if (s.matches("https://[A-Za-z0-9.-]+(:\\d+)?")) i.server = s;              // only a secure address may be given to every phone
            String a = j.optString("apk"); if (a.startsWith("https://github.com/shahrukhhamza/")) i.apk = a;
            i.version = j.optInt("version"); i.name = j.optString("name"); return i;
        } catch (Exception e) { return null; }
    }

    /** Follow the published server, unless the person typed their own. True when the address changed. */
    static boolean follow(Context c, Info i) {
        SharedPreferences p = c.getSharedPreferences("camguard", 0);
        if (i == null || i.server.isEmpty() || p.getBoolean("own_server", false) || i.server.equals(Server.base(c))) return false;
        Server.save(c, i.server); return true;
    }

    static int installed(Context c) {
        try { return c.getPackageManager().getPackageInfo(c.getPackageName(), 0).versionCode; } catch (Exception e) { return Integer.MAX_VALUE; }
    }
}
