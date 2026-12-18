package com.charm.launcher;

import android.app.Activity;
import android.media.AudioManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.VibratorManager;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.WindowManager;

public class VolumeActivity extends Activity implements Runnable {
    private static final long TIMEOUT_MS = 3200L;
    private AudioManager am;
    private Handler handler;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        WindowManager.LayoutParams lp = getWindow().getAttributes();
        lp.width = 1;
        lp.height = 1;
        lp.gravity = Gravity.TOP | Gravity.START;
        lp.flags |= WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                  | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH;
        getWindow().setAttributes(lp);

        am = getSystemService(AudioManager.class);
        handler = new Handler(Looper.getMainLooper());
        if (am != null) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_SAME, AudioManager.FLAG_SHOW_UI);
        }
        resetTimer();
    }

    private void resetTimer() {
        handler.removeCallbacks(this);
        handler.postDelayed(this, TIMEOUT_MS);
    }

    private void tick() {
        try {
            VibratorManager vm = getSystemService(VibratorManager.class);
            if (vm != null) {
                vm.getDefaultVibrator().vibrate(VibrationEffect.createPredefined(VibrationEffect.EFFECT_TICK));
            }
        } catch (Exception ignored) {}
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent e) {
        int code = e.getKeyCode();
        if (code == KeyEvent.KEYCODE_DPAD_UP || code == KeyEvent.KEYCODE_DPAD_DOWN) {
            if (e.getAction() == KeyEvent.ACTION_DOWN && am != null) {
                int dir = (code == KeyEvent.KEYCODE_DPAD_UP) ? AudioManager.ADJUST_RAISE : AudioManager.ADJUST_LOWER;
                am.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, AudioManager.FLAG_SHOW_UI);
                tick();
                resetTimer();
            }
            return true;
        }
        if (code == KeyEvent.KEYCODE_F12 || code == KeyEvent.KEYCODE_BACK) {
            if (e.getAction() == KeyEvent.ACTION_UP) {
                finishNow();
            }
            return true;
        }
        return super.dispatchKeyEvent(e);
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (event.getAction() == MotionEvent.ACTION_OUTSIDE) {
            finishNow();
            return true;
        }
        return super.onTouchEvent(event);
    }

    @Override
    public void run() {
        finishNow();
    }

    private void finishNow() {
        if (handler != null) handler.removeCallbacks(this);
        if (!isFinishing()) {
            finish();
            overridePendingTransition(0, 0);
        }
    }

    @Override
    protected void onDestroy() {
        if (handler != null) handler.removeCallbacks(this);
        super.onDestroy();
    }
}
