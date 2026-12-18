package com.charm.launcher;
import android.content.Context;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.os.VibratorManager;
public final class Haptics {
    public static void play(Context ctx, String type) {
        VibratorManager vm = ctx.getSystemService(VibratorManager.class);
        if (vm == null) return;
        Vibrator v = vm.getDefaultVibrator();
        if (v == null || !v.hasVibrator()) return;
        VibrationEffect e;
        switch (type == null ? "" : type) {
            case "detent": e = VibrationEffect.createPredefined(VibrationEffect.EFFECT_TICK); break;
            case "ptt_start": case "shutter": e = VibrationEffect.createPredefined(VibrationEffect.EFFECT_CLICK); break;
            case "ptt_stop": e = VibrationEffect.createPredefined(VibrationEffect.EFFECT_HEAVY_CLICK); break;
            case "tool": case "confirm": e = VibrationEffect.createPredefined(VibrationEffect.EFFECT_DOUBLE_CLICK); break;
            default: e = VibrationEffect.createOneShot(15, VibrationEffect.DEFAULT_AMPLITUDE); break;
        }
        v.vibrate(e);
    }
}
