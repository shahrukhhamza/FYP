package pk.camguard.app;

import android.content.Context;
import android.net.Uri;
import android.webkit.CookieManager;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** The CamGuard server this phone uses: its saved address, and small signed-in requests to it. */
final class Server {
    private Server() { }

    /** An answer from the server. code 401 means signed out. */
    static final class Reply {
        final int code; final String body;
        Reply(int code, String body) { this.code = code; this.body = body; }
    }

    static String base(Context c) { return c.getSharedPreferences("camguard", 0).getString("server", ""); }

    static void save(Context c, String base) { c.getSharedPreferences("camguard", 0).edit().putString("server", base).apply(); }

    /** The addresses to try for what the person typed, most likely first. */
    static List<String> candidates(String typed) {
        List<String> out = new ArrayList<>();
        String t = typed.trim().replaceAll("\\s+", "");
        String scheme = "";
        int s = t.indexOf("://");
        if (s >= 0) { scheme = t.substring(0, s).toLowerCase(java.util.Locale.ROOT); t = t.substring(s + 3); }
        t = t.replaceAll("[/?#].*$", "");
        if (t.isEmpty() || t.indexOf('@') >= 0) return out;
        boolean port = t.matches(".*:\\d+$");
        if (scheme.equals("https")) { out.add("https://" + t); return out; }
        if (port) { out.add("http://" + t); if (scheme.isEmpty()) out.add("https://" + t); return out; }
        boolean local = t.matches("[\\d.]+") || t.equals("localhost") || t.endsWith(".local") || t.indexOf('.') < 0;
        if (!local && scheme.isEmpty()) out.add("https://" + t);
        if (local) { out.add("http://" + t + ":8000"); out.add("http://" + t); }
        else { out.add("http://" + t); out.add("http://" + t + ":8000"); }
        return out;
    }

    /** True only when a CamGuard server answers there, not just any website. */
    static boolean isCamGuard(String base, int timeoutMs) {
        try {
            Reply r = request(base, "/api/me", null, timeoutMs, false);
            JSONObject j = new JSONObject(r.body);
            return r.code == 200 && j.has("setup") && j.has("roles") && j.has("user");
        } catch (Exception e) { return false; }
    }

    static Reply get(Context c, String path) throws IOException { return request(base(c), path, null, 9000, true); }

    static Reply post(Context c, String path, String key, String value) throws IOException {
        return request(base(c), path, URLEncoder.encode(key, "UTF-8") + "=" + URLEncoder.encode(value, "UTF-8"), 9000, true);
    }

    static Reply open(String base, String path, int timeoutMs) throws IOException { return request(base, path, null, timeoutMs, false); }

    /** Uses the same sign-in cookies as the pages, and keeps them renewed. */
    private static Reply request(String base, String path, String form, int timeoutMs, boolean signedIn) throws IOException {
        HttpURLConnection h = (HttpURLConnection) new URL(base + path).openConnection();
        try {
            h.setConnectTimeout(timeoutMs); h.setReadTimeout(timeoutMs); h.setInstanceFollowRedirects(false); h.setUseCaches(false);
            if (signedIn) { String k = CookieManager.getInstance().getCookie(base); if (k != null) h.setRequestProperty("Cookie", k); }
            if (form != null) {
                h.setRequestMethod("POST"); h.setDoOutput(true); h.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
                h.getOutputStream().write(form.getBytes("UTF-8"));
            }
            int code = h.getResponseCode();
            if (signedIn) for (Map.Entry<String, List<String>> e : h.getHeaderFields().entrySet())
                if ("set-cookie".equalsIgnoreCase(e.getKey())) for (String v : e.getValue()) CookieManager.getInstance().setCookie(base, v);
            InputStream in = code >= 400 ? h.getErrorStream() : h.getInputStream();
            ByteArrayOutputStream b = new ByteArrayOutputStream(); byte[] buf = new byte[16384]; int n;
            if (in != null) while ((n = in.read(buf)) > 0) { b.write(buf, 0, n); if (b.size() > 8000000) break; }
            return new Reply(code, b.toString("UTF-8"));
        } finally { h.disconnect(); }
    }

    static boolean signedIn(Context c) {
        String k = base(c).isEmpty() ? null : CookieManager.getInstance().getCookie(base(c));
        return k != null && k.matches("(?s).*\\bcg_session=\"?[^;\\s\"].*");       // the server puts quotes around some sessions
    }

    static boolean same(String base, Uri u) {
        Uri b = Uri.parse(base);
        return b.getScheme() != null && b.getScheme().equalsIgnoreCase(u.getScheme()) && b.getHost() != null && b.getHost().equalsIgnoreCase(u.getHost()) && port(b) == port(u);
    }

    private static int port(Uri u) { return u.getPort() > 0 ? u.getPort() : "https".equalsIgnoreCase(u.getScheme()) ? 443 : 80; }
}
