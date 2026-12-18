package com.charm.launcher;

import android.app.Activity;
import android.app.admin.DevicePolicyManager;
import android.content.ComponentName;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

public class MainActivity extends Activity {
    private static MainActivity activeInstance = null;
    private static final String CHARM_URL = "https://gemini-charm-168453102529.us-central1.run.app/?v=native";
    private WebView web;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private long lastTapUp = 0L;
    private boolean pttActive = false;
    private Runnable pendingSelect = null;
    private boolean topZoneHeld = false;
    private boolean topZoneUsedWheel = false;
    private AudioFocusRequest audioFocusReq = null;

    private final Runnable startPtt = () -> {
        pttActive = true;
        requestAudioFocus();
        js("window.charmPTT && window.charmPTT(true)");
        Haptics.play(this, "ptt_start");
    };

    private static final class CharmChromeClient extends WebChromeClient {
        private final MainActivity act;
        private final String expectedHost;
        CharmChromeClient(MainActivity act, String expectedHost) {
            this.act = act;
            this.expectedHost = expectedHost;
        }
        @Override
        public void onPermissionRequest(PermissionRequest req) {
            act.runOnUiThread(() -> {
                if (req.getOrigin() != null && expectedHost != null && expectedHost.equals(req.getOrigin().getHost())) {
                    req.grant(req.getResources());
                } else {
                    req.deny();
                }
            });
        }
    }

    private static final class CharmWebClient extends WebViewClient {
        @Override
        public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame()) {
                v.loadUrl("file:///android_asset/offline.html");
            }
        }
    }

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setDecorFitsSystemWindows(false);
        setVolumeControlStream(AudioManager.STREAM_MUSIC);
        // Gate WebView remote debugging strictly to debuggable builds.
        boolean debuggable = (getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0;
        WebView.setWebContentsDebuggingEnabled(debuggable);
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#04060c"));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        web.setFocusable(true);
        web.setWebChromeClient(new CharmChromeClient(this, Uri.parse(CHARM_URL).getHost()));
        web.setWebViewClient(new CharmWebClient());
        web.addJavascriptInterface(new CharmNative(this), "CharmNative");
        setContentView(web);
        goImmersive();
        web.loadUrl(CHARM_URL);
    }

    public void js(String code) {
        runOnUiThread(() -> {
            if (web != null) web.evaluateJavascript(code, null);
        });
    }

    private void goImmersive() {
        WindowInsetsController c = getWindow().getInsetsController();
        if (c != null) {
            c.hide(WindowInsets.Type.systemBars());
            c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        }
    }

    public static boolean isForeground() {
        return activeInstance != null;
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (intent != null && intent.getBooleanExtra("auto_ptt", false)) {
            intent.removeExtra("auto_ptt");
            handler.postDelayed(startPtt, 120L);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        activeInstance = this;
        goImmersive();
        Intent it = getIntent();
        if (it != null && it.getBooleanExtra("auto_ptt", false)) {
            it.removeExtra("auto_ptt");
            handler.postDelayed(startPtt, 180L);
        }
    }

    public void onPttEnded() {
        runOnUiThread(() -> {
            handler.removeCallbacks(startPtt);
            pttActive = false;
        });
    }

    public void requestAudioFocus() {
        runOnUiThread(() -> {
            AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
            if (am == null) return;
            if (audioFocusReq == null) {
                AudioAttributes attrs = new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ASSISTANT)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build();
                audioFocusReq = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
                    .setAudioAttributes(attrs)
                    .setAcceptsDelayedFocusGain(false)
                    .setOnAudioFocusChangeListener(focusChange -> {})
                    .build();
            }
            am.requestAudioFocus(audioFocusReq);
        });
    }

    public void releaseAudioFocus() {
        runOnUiThread(() -> {
            if (audioFocusReq == null) return;
            AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                am.abandonAudioFocusRequest(audioFocusReq);
            }
            audioFocusReq = null;
        });
    }

    @Override
    protected void onPause() {
        handler.removeCallbacks(startPtt);
        if (pendingSelect != null) {
            handler.removeCallbacks(pendingSelect);
            pendingSelect = null;
        }
        if (pttActive) {
            pttActive = false;
            js("window.charmPTT && window.charmPTT(false)");
            Haptics.play(this, "ptt_stop");
        }
        releaseAudioFocus();
        topZoneHeld = false;
        topZoneUsedWheel = false;
        if (activeInstance == this) activeInstance = null;
        super.onPause();
    }

    public static void togglePttFromRemote() {
        MainActivity a = activeInstance;
        if (a == null) return;
        a.runOnUiThread(() -> {
            a.handler.removeCallbacks(a.startPtt);
            if (a.pttActive) {
                a.pttActive = false;
                a.js("window.charmPTT && window.charmPTT(false)");
                Haptics.play(a, "ptt_stop");
            } else {
                a.pttActive = true;
                a.requestAudioFocus();
                a.js("window.charmPTT && window.charmPTT(true)");
                Haptics.play(a, "ptt_start");
            }
        });
    }

    public void onWindowFocusChanged(boolean f) {
        super.onWindowFocusChanged(f);
        if (f) goImmersive();
    }

    @Override
    public boolean dispatchTouchEvent(MotionEvent ev) {
        int action = ev.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) {
            int h = getWindow().getDecorView().getHeight();
            topZoneHeld = h > 0 && ev.getRawY() < (h / 3f);
            topZoneUsedWheel = false;
        } else if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            boolean swallow = topZoneHeld && topZoneUsedWheel;
            topZoneHeld = false;
            topZoneUsedWheel = false;
            if (swallow && action == MotionEvent.ACTION_UP) {
                MotionEvent cancel = MotionEvent.obtain(ev);
                cancel.setAction(MotionEvent.ACTION_CANCEL);
                boolean res = super.dispatchTouchEvent(cancel);
                cancel.recycle();
                return res;
            }
        }
        return super.dispatchTouchEvent(ev);
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        int code = e.getKeyCode();
        if (code == KeyEvent.KEYCODE_DPAD_UP || code == KeyEvent.KEYCODE_DPAD_DOWN) {
            if (e.getAction() == KeyEvent.ACTION_DOWN) {
                if (topZoneHeld) {
                    topZoneUsedWheel = true;
                    AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
                    if (am != null) {
                        int dir = (code == KeyEvent.KEYCODE_DPAD_UP) ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER;
                        am.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, 0);
                    }
                    Haptics.play(this, "detent");
                } else {
                    js("window.charmWheel && window.charmWheel(" + (code == KeyEvent.KEYCODE_DPAD_UP ? -1 : 1) + ")");
                    Haptics.play(this, "detent");
                }
            }
            return true;
        }
        if (code == KeyEvent.KEYCODE_VOLUME_UP || code == KeyEvent.KEYCODE_VOLUME_DOWN) {
            if (e.getAction() == KeyEvent.ACTION_DOWN) {
                AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
                if (am != null) {
                    int dir = (code == KeyEvent.KEYCODE_VOLUME_UP) ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER;
                    am.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, AudioManager.FLAG_SHOW_UI);
                }
                Haptics.play(this, "detent");
            }
            return true;
        }
        if (code == KeyEvent.KEYCODE_F12) {
            handleSideButton(e);
            return true;
        }
        return super.dispatchKeyEvent(e);
    }

    private void handleSideButton(KeyEvent e) {
        if (e.getRepeatCount() > 0) return;
        long now = SystemClock.uptimeMillis();
        if (e.getAction() == KeyEvent.ACTION_DOWN) {
            if (pendingSelect != null) {
                handler.removeCallbacks(pendingSelect);
                pendingSelect = null;
            }
            handler.postDelayed(startPtt, 250L);
        } else if (e.getAction() == KeyEvent.ACTION_UP) {
            handler.removeCallbacks(startPtt);
            if (pttActive) {
                pttActive = false;
                js("window.charmPTT && window.charmPTT(false)");
                Haptics.play(this, "ptt_stop");
            } else if (now - lastTapUp < 550L) {
                lastTapUp = 0L;
                android.util.Log.i("CharmNative", "Double-tap detected -> lockScreen()");
                lockScreen();
            } else {
                lastTapUp = now;
                final long t = now;
                pendingSelect = () -> {
                    if (lastTapUp == t) {
                        lastTapUp = 0L;
                        js("window.charmSelect && window.charmSelect()");
                    }
                };
                handler.postDelayed(pendingSelect, 550L);
            }
        }
    }

    private void lockScreen() {
        if (!LockService.lockScreen()) {
            android.util.Log.w("CharmNative", "LockService not connected");
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
    }
}
