package pk.camguard.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.app.NotificationManager;
import android.content.ClipData;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.provider.MediaStore;
import android.provider.Settings;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;
import android.widget.Toast;

/** Shows the CamGuard pages from the server: the full app for administrators and operators, the guard app for guards. */
public class MainActivity extends Activity {
    static volatile boolean visible;                       // the page rings by itself while it is on screen
    private static final int PICK = 1;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private WebView web; private View lost, busy; private String base = ""; private boolean failed, warned; private volatile long checked; private ValueCallback<Uri[]> picking;

    private final Runnable watch = new Runnable() { @Override public void run() {
        if (lost.getVisibility() == View.VISIBLE) load(web.getUrl());                   // comes back by itself when the server does
        else if (Server.signedIn(MainActivity.this)) { AlertService.start(MainActivity.this); askOnce(); }
        ui.postDelayed(this, 5000);
    } };

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); setContentView(R.layout.main);
        lost = findViewById(R.id.lost); busy = findViewById(R.id.busy);
        findViewById(R.id.retry).setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { lost.setVisibility(View.GONE); load(web.getUrl()); } });
        findViewById(R.id.change).setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { change(); } });
        base = Server.base(this);
        if (base.isEmpty()) { change(); finish(); return; }
        makeWeb();
        if (b == null || web.restoreState(b) == null) load(target(getIntent()));
    }

    /** Each start: has the server moved, and is there a newer app? */
    private void checkUpdates() {
        if (android.os.SystemClock.elapsedRealtime() - checked < 3600000 && checked > 0) return;
        checked = android.os.SystemClock.elapsedRealtime();
        new Thread() { @Override public void run() {
            final Updates.Info i = Updates.fetch();
            if (i == null) { checked = 0; return; }
            runOnUiThread(new Runnable() { @Override public void run() {
                if (isFinishing() || isDestroyed()) return;
                if (Updates.follow(MainActivity.this, i)) { stopService(new Intent(MainActivity.this, AlertService.class)); base = Server.base(MainActivity.this); lost.setVisibility(View.GONE); makeWeb(); load(base + "/"); }
                if (i.version > Updates.installed(MainActivity.this) && !i.apk.isEmpty()) offer(i);
            } });
        } }.start();
    }

    private void offer(final Updates.Info i) {
        new AlertDialog.Builder(this).setTitle("CamGuard " + i.name + " is ready").setMessage("Download it and open the file to install it over this version. You stay signed in.")
                .setPositiveButton("Download", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d, int w) {
                    try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(i.apk))); } catch (Exception e) { Toast.makeText(MainActivity.this, "No browser on this phone", Toast.LENGTH_LONG).show(); }
                } }).setNegativeButton("Later", null).show();
    }

    /** An alert notification opens the guard's alert; everything else opens the start page. */
    private String target(Intent i) { String p = i == null ? null : i.getStringExtra("path"); return base + (p != null && p.startsWith("/") ? p : "/"); }

    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i); setIntent(i);
        String now = Server.base(this);
        if ("reload".equals(i.getAction()) || !now.equals(base)) { base = now; makeWeb(); load(base + "/"); }
        else if (i.hasExtra("path")) load(target(i));
    }

    private void load(String url) {
        failed = false; busy.setVisibility(lost.getVisibility() == View.VISIBLE ? View.GONE : View.VISIBLE);
        web.loadUrl(url != null && Server.same(base, Uri.parse(url)) ? url : base + "/");
    }

    private void change() { startActivity(new Intent(this, ConnectActivity.class)); }

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    private void makeWeb() {
        FrameLayout box = findViewById(R.id.web); box.removeAllViews(); if (web != null) web.destroy();
        web = new WebView(this); web.setBackgroundColor(getResources().getColor(R.color.bg, getTheme()));
        box.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true); s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false); s.setAllowContentAccess(false); s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setBuiltInZoomControls(true); s.setDisplayZoomControls(false);
        s.setUserAgentString(s.getUserAgentString() + " CamGuardApp/1.0");
        CookieManager.getInstance().setAcceptCookie(true);
        web.addJavascriptInterface(new Object() {
            @JavascriptInterface public void print() { ui.post(new Runnable() { @Override public void run() { printPage(); } }); }
        }, "CamGuardApp");
        web.setWebViewClient(new Client()); web.setWebChromeClient(new Chrome());
        web.setDownloadListener(new DownloadListener() {
            @Override public void onDownloadStart(String url, String agent, String disposition, String mime, long size) { download(url, disposition, mime); }
        });
    }

    private final class Client extends WebViewClient {
        @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            if (Server.same(base, u)) return false;
            String s = u.getScheme();                      // phone numbers, Telegram and other websites open in their own app
            if ("tel".equals(s) || "mailto".equals(s) || "https".equals(s) || "http".equals(s) || "tg".equals(s)) {
                try { startActivity(new Intent("tel".equals(s) ? Intent.ACTION_DIAL : Intent.ACTION_VIEW, u)); }
                catch (Exception e) { Toast.makeText(MainActivity.this, "No app on this phone can open that", Toast.LENGTH_LONG).show(); }
            }
            return true;
        }

        @Override public void onPageFinished(WebView v, String url) {
            busy.setVisibility(View.GONE);
            if (failed) return;
            lost.setVisibility(View.GONE); CookieManager.getInstance().flush();
            v.evaluateJavascript("window.print=function(){CamGuardApp.print()}", null);
            if (visible && Server.signedIn(MainActivity.this)) AlertService.start(MainActivity.this);
        }

        @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame()) fail("This phone could not open " + base + ". Check that CamGuard is running and that this phone has a connection. If the server is a laptop, use the same Wi-Fi.");
        }

        @Override public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
            if (r.isForMainFrame() && e.getStatusCode() >= 500) fail("The address " + base + " answered, but CamGuard is not running behind it (error " + e.getStatusCode() + "). Start it, or change the server if the link is old.");
        }

        @Override public void onReceivedSslError(WebView v, SslErrorHandler h, SslError e) {
            h.cancel(); fail("The security certificate of " + base + " is not valid, so CamGuard did not connect.");
        }

        @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) { makeWeb(); load(base + "/"); return true; }
    }

    private void fail(String why) { failed = true; busy.setVisibility(View.GONE); ((TextView) findViewById(R.id.why)).setText(why); lost.setVisibility(View.VISIBLE); }

    private final class Chrome extends WebChromeClient {
        @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
            if (picking != null) picking.onReceiveValue(null);
            picking = cb;
            String[] types = p.getAcceptTypes(); String type = types != null && types.length > 0 && types[0].contains("/") ? types[0] : "*/*";
            Intent pick = new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType(type), all = Intent.createChooser(pick, "Choose");
            if (type.startsWith("image/")) {
                PhotoProvider.file(MainActivity.this).delete();
                Intent cam = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, PhotoProvider.URI);
                cam.setClipData(ClipData.newRawUri("", PhotoProvider.URI)); cam.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                all.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{cam});
                if (p.isCaptureEnabled()) all = cam;
            }
            try { startActivityForResult(all, PICK); }
            catch (Exception e) { picking = null; Toast.makeText(MainActivity.this, "No app on this phone can choose a file", Toast.LENGTH_LONG).show(); return false; }
            return true;
        }
    }

    @Override protected void onActivityResult(int code, int result, Intent d) {
        super.onActivityResult(code, result, d);
        if (code != PICK || picking == null) return;
        Uri u = result != RESULT_OK ? null : d != null && d.getData() != null ? d.getData() : PhotoProvider.file(this).length() > 0 ? PhotoProvider.URI : null;
        picking.onReceiveValue(u == null ? null : new Uri[]{u}); picking = null;
    }

    private void download(String url, String disposition, String mime) {
        if (!Server.same(base, Uri.parse(url))) return;
        String name = URLUtil.guessFileName(url, disposition, mime);
        try {
            DownloadManager.Request r = new DownloadManager.Request(Uri.parse(url)).setTitle(name).setMimeType(mime)
                    .addRequestHeader("Cookie", String.valueOf(CookieManager.getInstance().getCookie(url)))
                    .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            if (Build.VERSION.SDK_INT >= 29) r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
            else r.setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, name);
            ((DownloadManager) getSystemService(DOWNLOAD_SERVICE)).enqueue(r);
            Toast.makeText(this, "Downloading " + name, Toast.LENGTH_LONG).show();
        } catch (Exception e) { Toast.makeText(this, "Could not download the file", Toast.LENGTH_LONG).show(); }
    }

    private void printPage() {
        PrintManager p = (PrintManager) getSystemService(Context.PRINT_SERVICE);
        if (p != null) p.print("CamGuard", web.createPrintDocumentAdapter("CamGuard"), new PrintAttributes.Builder().build());
    }

    /** After the first sign-in: allow notifications, and let alerts arrive while the phone sleeps. Each is asked once. */
    private void askOnce() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED && first("asked_notify")) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 2); return;
        }
        if (!hasWindowFocus()) return;
        if (!warned && !((NotificationManager) getSystemService(NOTIFICATION_SERVICE)).areNotificationsEnabled()) {
            warned = true;
            new AlertDialog.Builder(this).setTitle("Alerts cannot ring on this phone").setMessage("Notifications are turned off for CamGuard, so this phone stays silent when the app is closed. Turn them on in Settings.")
                    .setPositiveButton("Open Settings", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d, int w) {
                        Intent i = Build.VERSION.SDK_INT >= 26 ? new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName()) : new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()));
                        try { startActivity(i); } catch (Exception e) { /* not on this phone */ }
                    } }).setNegativeButton("Not now", null).show();
            return;
        }
        final PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        if (pm.isIgnoringBatteryOptimizations(getPackageName()) || !first("asked_battery")) return;
        new AlertDialog.Builder(this).setTitle("Let alerts ring while the phone sleeps").setMessage("Android can pause CamGuard to save battery, and then an alert would come late. Press Allow, then Allow again on the next message.")
                .setPositiveButton("Allow", new DialogInterface.OnClickListener() { @SuppressLint("BatteryLife") @Override public void onClick(DialogInterface d, int w) {
                    try { startActivity(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName()))); } catch (Exception e) { /* not on this phone */ }
                } }).setNegativeButton("Not now", null).show();
    }

    private boolean first(String key) {
        if (getSharedPreferences("camguard", 0).getBoolean(key, false)) return false;
        getSharedPreferences("camguard", 0).edit().putBoolean(key, true).apply(); return true;
    }

    @Override public void onBackPressed() {
        if (web != null && lost.getVisibility() != View.VISIBLE && web.canGoBack()) { web.goBack(); return; }
        new AlertDialog.Builder(this).setTitle("Leave CamGuard?").setMessage("Connected to " + base + "\n\nIf you are signed in, alerts still arrive after you leave.")
                .setPositiveButton("Leave", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d, int w) { moveTaskToBack(true); } })
                .setNeutralButton(R.string.change_server, new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d, int w) { change(); } })
                .setNegativeButton("Stay", null).show();
    }

    @Override protected void onSaveInstanceState(Bundle b) { super.onSaveInstanceState(b); if (web != null) web.saveState(b); }
    @Override protected void onResume() { super.onResume(); if (web == null) return; visible = true; web.onResume(); checkUpdates(); ui.removeCallbacks(watch); ui.postDelayed(watch, 2000); }
    @Override protected void onPause() { visible = false; ui.removeCallbacks(watch); if (web != null) { web.onPause(); CookieManager.getInstance().flush(); } super.onPause(); }
    @Override protected void onDestroy() { if (web != null) { ((ViewGroup) web.getParent()).removeView(web); web.destroy(); } super.onDestroy(); }
}
