package pk.camguard.app;

import android.app.Activity;
import android.app.KeyguardManager;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.view.WindowManager;
import android.widget.TextView;

/** The full-screen alert on a locked phone. It shows only what and where; the app itself still needs the phone unlocked. */
public class AlarmActivity extends Activity {
    private static AlarmActivity open; private int id;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (Build.VERSION.SDK_INT < 27) getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED | WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        setContentView(R.layout.alarm); open = this; show(getIntent());
        findViewById(R.id.ack).setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) {
            startService(AlertService.ack(AlarmActivity.this, id)); finish();
        } });
        findViewById(R.id.open).setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) {
            if (Build.VERSION.SDK_INT >= 26) ((KeyguardManager) getSystemService(KEYGUARD_SERVICE)).requestDismissKeyguard(AlarmActivity.this, null);
            startActivity(AlertService.page(AlarmActivity.this)); finish();
        } });
    }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); show(i); }

    private void show(Intent i) {
        id = i.getIntExtra("id", 0);
        ((TextView) findViewById(R.id.title)).setText(i.getStringExtra("title")); ((TextView) findViewById(R.id.place)).setText(i.getStringExtra("place"));
    }

    /** The alert was answered somewhere else, or passed to another guard. */
    static void over(final int id) { final AlarmActivity a = open; if (a != null) a.runOnUiThread(new Runnable() { @Override public void run() { if (a.id == id) a.finish(); } }); }

    @Override protected void onDestroy() { if (open == this) open = null; super.onDestroy(); }
}
