package com.charm.launcher;

import android.accessibilityservice.AccessibilityService;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.PowerManager;
import android.os.SystemClock;
import android.provider.Settings;
import android.media.AudioManager;
import android.view.KeyEvent;
import android.view.Surface;
import android.view.accessibility.AccessibilityEvent;

public class LockService extends AccessibilityService implements SensorEventListener {
    private static LockService instance;

    private SensorManager sensorManager;
    private Sensor accel;
    private boolean listening = false;
    private int currentRot = -1;
    private int pendingRot = -1;
    private long pendingSince = 0L;
    private ScreenReceiver screenRx;
    private String fgPkg = "";
    private long lastF12Up = 0L;
    private final android.os.Handler handler = new android.os.Handler(android.os.Looper.getMainLooper());
    private Runnable pendingLaunch = null;
    private Runnable holdLaunchPtt = null;
    private boolean f12HeldExternal = false;

    private void launchCharm(boolean autoPtt) {
        Intent i = new Intent(this, MainActivity.class);
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT);
        if (autoPtt) i.putExtra("auto_ptt", true);
        try { startActivity(i); } catch (Exception ignored) {}
    }

    private static final class ScreenReceiver extends BroadcastReceiver {
        private final LockService svc;
        ScreenReceiver(LockService svc) { this.svc = svc; }
        @Override
        public void onReceive(Context ctx, Intent intent) {
            if (intent == null) return;
            String act = intent.getAction();
            if (Intent.ACTION_SCREEN_OFF.equals(act)) {
                svc.stopSensor();
            } else if (Intent.ACTION_SCREEN_ON.equals(act)) {
                svc.startSensor();
            }
        }
    }

    @Override
    protected void onServiceConnected() {
        instance = this;
        sensorManager = (SensorManager) getSystemService(SENSOR_SERVICE);
        if (sensorManager != null) {
            accel = sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER);
        }
        screenRx = new ScreenReceiver(this);
        IntentFilter f = new IntentFilter();
        f.addAction(Intent.ACTION_SCREEN_ON);
        f.addAction(Intent.ACTION_SCREEN_OFF);
        registerReceiver(screenRx, f, Context.RECEIVER_NOT_EXPORTED);

        PowerManager pm = (PowerManager) getSystemService(POWER_SERVICE);
        if (pm == null || pm.isInteractive()) {
            startSensor();
        }
    }

    void startSensor() {
        if (listening || sensorManager == null || accel == null) return;
        listening = sensorManager.registerListener(this, accel, SensorManager.SENSOR_DELAY_NORMAL);
    }

    void stopSensor() {
        if (!listening || sensorManager == null) return;
        sensorManager.unregisterListener(this);
        listening = false;
        pendingRot = -1;
    }

    @Override
    public void onSensorChanged(SensorEvent e) {
        if (e.sensor.getType() != Sensor.TYPE_ACCELEROMETER) return;
        float x = e.values[0], y = e.values[1], z = e.values[2];
        if (Math.abs(z) > 7.5f) return;

        int cand = -1;
        if (y > 6.5f && Math.abs(x) < 4.5f) {
            cand = Surface.ROTATION_0;
        } else if (x > 6.5f && Math.abs(y) < 4.5f) {
            cand = Surface.ROTATION_90;
        } else if (x < -6.5f && Math.abs(y) < 4.5f) {
            cand = Surface.ROTATION_270;
        }
        if (cand == -1 || cand == currentRot) {
            pendingRot = -1;
            return;
        }
        long now = SystemClock.uptimeMillis();
        if (cand != pendingRot) {
            pendingRot = cand;
            pendingSince = now;
            return;
        }
        if (now - pendingSince < 450L) return;

        if (Settings.System.canWrite(this)) {
            try {
                Settings.System.putInt(getContentResolver(), Settings.System.ACCELEROMETER_ROTATION, 0);
                Settings.System.putInt(getContentResolver(), Settings.System.USER_ROTATION, cand);
                currentRot = cand;
            } catch (Exception ignored) {}
        }
    }

    @Override
    public void onAccuracyChanged(Sensor sensor, int accuracy) {}

    @Override
    public void onAccessibilityEvent(AccessibilityEvent e) {
        if (e != null && e.getEventType() == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED && e.getPackageName() != null) {
            String pkg = e.getPackageName().toString();
            if (!"com.android.systemui".equals(pkg)) {
                fgPkg = pkg;
            }
        }
    }

    private boolean isMediaAppForeground() {
        return "com.google.android.apps.youtube.music".equals(fgPkg)
            || "com.google.android.youtube".equals(fgPkg);
    }

    @Override
    protected boolean onKeyEvent(KeyEvent e) {
        int code = e.getKeyCode();
        boolean inCharm = MainActivity.isForeground();
        // Global side button (F12) when outside Charm:
        // hold >=250ms -> open Charm + start PTT; single-tap -> open Charm; double-tap -> sleep
        if (code == KeyEvent.KEYCODE_F12 && !inCharm) {
            if (e.getRepeatCount() > 0) return true;
            if (e.getAction() == KeyEvent.ACTION_DOWN) {
                if (pendingLaunch != null) { handler.removeCallbacks(pendingLaunch); pendingLaunch = null; }
                f12HeldExternal = false;
                holdLaunchPtt = () -> {
                    f12HeldExternal = true;
                    lastF12Up = 0L;
                    launchCharm(true);
                };
                handler.postDelayed(holdLaunchPtt, 250L);
                return true;
            } else if (e.getAction() == KeyEvent.ACTION_UP) {
                if (holdLaunchPtt != null) { handler.removeCallbacks(holdLaunchPtt); holdLaunchPtt = null; }
                if (f12HeldExternal) {
                    f12HeldExternal = false;
                    return true;
                }
                long now = SystemClock.uptimeMillis();
                if (now - lastF12Up < 550L) {
                    lastF12Up = 0L;
                    performGlobalAction(GLOBAL_ACTION_LOCK_SCREEN);
                } else {
                    lastF12Up = now;
                    final long t = now;
                    pendingLaunch = () -> {
                        if (lastF12Up == t) {
                            lastF12Up = 0L;
                            launchCharm(false);
                        }
                    };
                    handler.postDelayed(pendingLaunch, 550L);
                }
                return true;
            }
            return true;
        }
        // AirPods controls when Charm is in the foreground:
        // single-squeeze -> PTT toggle; double/triple-squeeze or BT volume -> media volume
        if (inCharm) {
            if (code == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE || code == KeyEvent.KEYCODE_HEADSETHOOK) {
                if (e.getAction() == KeyEvent.ACTION_DOWN && e.getRepeatCount() == 0) {
                    MainActivity.togglePttFromRemote();
                }
                return true;
            }
            if (code == KeyEvent.KEYCODE_VOLUME_UP || code == KeyEvent.KEYCODE_VOLUME_DOWN
                    || code == KeyEvent.KEYCODE_MEDIA_NEXT || code == KeyEvent.KEYCODE_MEDIA_PREVIOUS) {
                if (e.getAction() == KeyEvent.ACTION_DOWN) {
                    AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
                    if (am != null) {
                        boolean up = (code == KeyEvent.KEYCODE_VOLUME_UP || code == KeyEvent.KEYCODE_MEDIA_NEXT);
                        am.adjustStreamVolume(
                            AudioManager.STREAM_MUSIC,
                            up ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER,
                            AudioManager.FLAG_SHOW_UI
                        );
                    }
                    Haptics.play(this, "detent");
                }
                return true;
            }
        }
        if (isMediaAppForeground() && (code == KeyEvent.KEYCODE_DPAD_UP || code == KeyEvent.KEYCODE_DPAD_DOWN)) {
            if (e.getAction() == KeyEvent.ACTION_DOWN) {
                AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
                if (am != null) {
                    int dir = (code == KeyEvent.KEYCODE_DPAD_UP) ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER;
                    am.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, 0);
                }
                Haptics.play(this, "detent");
            }
            return true;
        }
        return super.onKeyEvent(e);
    }

    @Override
    public void onInterrupt() {}

    @Override
    public void onDestroy() {
        stopSensor();
        if (screenRx != null) {
            try { unregisterReceiver(screenRx); } catch (Exception ignored) {}
            screenRx = null;
        }
        if (instance == this) instance = null;
        super.onDestroy();
    }

    public static boolean lockScreen() {
        LockService s = instance;
        return s != null && s.performGlobalAction(GLOBAL_ACTION_LOCK_SCREEN);
    }
}
