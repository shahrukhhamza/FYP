package pk.camguard.app;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/** First screen: which CamGuard server to use. Nothing is saved until a CamGuard server really answers. */
public class ConnectActivity extends Activity {
    private EditText addr; private TextView msg; private Button go, find;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b); setContentView(R.layout.connect);
        addr = findViewById(R.id.addr); msg = findViewById(R.id.msg); go = findViewById(R.id.go); find = findViewById(R.id.find);
        if (b == null) addr.setText(Server.base(this));
        if (Server.base(this).isEmpty()) hosted();
        go.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { connect(); } });
        find.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { search(); } });
        addr.setOnEditorActionListener(new TextView.OnEditorActionListener() {
            @Override public boolean onEditorAction(TextView v, int id, KeyEvent e) { if (e == null || e.getAction() == KeyEvent.ACTION_DOWN) connect(); return true; }
        });
    }

    /** First start: use the hosted server if one is published, so nobody has to type an address. */
    private void hosted() {
        busy(true, "Looking for your CamGuard server...", false);
        new Thread() { @Override public void run() {
            final Updates.Info i = Updates.fetch(); final boolean ok = i != null && !i.server.isEmpty() && Server.isCamGuard(i.server, 10000);
            runOnUiThread(new Runnable() { @Override public void run() {
                if (isFinishing() || isDestroyed()) return;
                busy(false, "", false); if (ok) use(i.server, false);
            } });
        } }.start();
    }

    private void busy(boolean on, String text, boolean bad) {
        go.setEnabled(!on); find.setEnabled(!on); go.setAlpha(on ? .5f : 1); find.setAlpha(on ? .5f : 1);
        msg.setText(text); msg.setTextColor(getColor2(bad ? R.color.bad : R.color.ink2));
    }

    private int getColor2(int id) { return getResources().getColor(id, getTheme()); }

    private void connect() {
        if (!go.isEnabled()) return;
        final List<String> tries = Server.candidates(addr.getText().toString());
        if (tries.isEmpty()) { busy(false, "Type the server address first.", true); return; }
        InputMethodManager im = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE); if (im != null) im.hideSoftInputFromWindow(addr.getWindowToken(), 0);
        busy(true, "Connecting...", false);
        new Thread() { @Override public void run() {
            String ok = null;
            for (String t : tries) if (Server.isCamGuard(t, 8000)) { ok = t; break; }
            done(ok, "No CamGuard server answered at that address. Check that it is running, that the address is right, and that this phone is on the same Wi-Fi if the server is a laptop.");
        } }.start();
    }

    /** Looks at every address on this Wi-Fi or hotspot for a CamGuard server on port 8000. */
    private void search() {
        busy(true, "Looking on this Wi-Fi. This takes a few seconds...", false);
        new Thread() { @Override public void run() {
            final AtomicReference<String> hit = new AtomicReference<>();
            ExecutorService pool = Executors.newFixedThreadPool(48);
            for (final String ip : neighbours()) pool.execute(new Runnable() { @Override public void run() {
                if (hit.get() != null) return;
                Socket s = new Socket();
                try { s.connect(new InetSocketAddress(ip, 8000), 1200); } catch (Exception e) { return; } finally { try { s.close(); } catch (Exception e) { /* closed */ } }
                String base = "http://" + ip + ":8000";
                if (Server.isCamGuard(base, 5000)) hit.compareAndSet(null, base);
            } });
            pool.shutdown();
            try { pool.awaitTermination(25, TimeUnit.SECONDS); } catch (InterruptedException e) { /* give up */ }
            pool.shutdownNow();
            done(hit.get(), "Nothing found. Start CamGuard on the laptop, connect both to the same Wi-Fi, and allow Python in the laptop's firewall. Some public Wi-Fi blocks this: use a phone hotspot or the online address.");
        } }.start();
    }

    private static Set<String> neighbours() {
        Set<String> out = new LinkedHashSet<>();
        try {
            List<NetworkInterface> all = new ArrayList<>(Collections.list(NetworkInterface.getNetworkInterfaces()));
            for (NetworkInterface n : all) {
                if (!n.isUp() || n.isLoopback() || n.isPointToPoint()) continue;
                for (InterfaceAddress a : n.getInterfaceAddresses()) {
                    InetAddress i = a.getAddress();
                    if (!(i instanceof Inet4Address) || !i.isSiteLocalAddress()) continue;
                    String ip = i.getHostAddress(), net = ip.substring(0, ip.lastIndexOf('.') + 1);
                    for (int k = 1; k < 255; k++) if (!(net + k).equals(ip)) out.add(net + k);
                }
            }
        } catch (Exception e) { /* no network */ }
        return out;
    }

    private void done(final String base, final String problem) {
        runOnUiThread(new Runnable() { @Override public void run() {
            if (isFinishing() || isDestroyed()) return;
            if (base == null) { busy(false, problem, true); return; }
            use(base, true);
        } });
    }

    private void use(String base, boolean own) {
        getSharedPreferences("camguard", 0).edit().putBoolean("own_server", own).apply();
        if (!base.equals(Server.base(ConnectActivity.this))) stopService(new Intent(ConnectActivity.this, AlertService.class));
        Server.save(ConnectActivity.this, base);
        startActivity(new Intent(ConnectActivity.this, MainActivity.class).setAction("reload").addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_NEW_TASK));
        finish();
    }
}
