package com.charm.launcher;

import android.app.SearchManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.AudioManager;
import android.net.Uri;
import android.provider.MediaStore;
import android.webkit.JavascriptInterface;
import org.json.JSONObject;

public class CharmNative {
    private static final String PKG_YOUTUBE = "com.google.android.youtube";
    private static final String PKG_YT_MUSIC = "com.google.android.apps.youtube.music";
    private final MainActivity act;

    public CharmNative(MainActivity act) { this.act = act; }

    @JavascriptInterface public String getToken() { return CharmConfig.TOKEN; }
    @JavascriptInterface public boolean isNative() { return true; }
    @JavascriptInterface public void haptic(String type) { Haptics.play(act, type); }
    @JavascriptInterface public void onPttStarted() { act.requestAudioFocus(); }
    @JavascriptInterface public void onPttEnded() { act.onPttEnded(); }
    @JavascriptInterface public void onTurnEnded() { act.releaseAudioFocus(); }

    @JavascriptInterface public void handleAction(String json) {
        try {
            JSONObject o = new JSONObject(json);
            String action = o.optString("action", "");
            switch (action) {
                case "play_youtube":
                    playYouTube(
                        o.optString("video_id", ""),
                        o.optString("url", ""),
                        o.optString("query", "")
                    );
                    break;
                case "play_youtube_music":
                    playYouTubeMusic(
                        o.optString("video_id", ""),
                        o.optString("url", ""),
                        o.optString("query", "")
                    );
                    break;
                case "open_browser": {
                    String url = o.optString("url", "");
                    if (url.startsWith("https://")) launchExternal(url);
                    break;
                }
                case "capture_vision":
                    act.js("window.charmCaptureVision && window.charmCaptureVision()");
                    break;
                case "set_volume":
                    setVolume(o.optInt("percent", 50));
                    break;
                default:
                    act.js("console.warn('CharmNative: unknown action')");
                    break;
            }
            Haptics.play(act, "tool");
        } catch (Exception ignored) {}
    }

    private boolean isInstalled(String pkg) {
        try {
            act.getPackageManager().getPackageInfo(pkg, 0);
            return true;
        } catch (PackageManager.NameNotFoundException e) {
            return false;
        }
    }

    private boolean tryStart(Intent i) {
        if (i == null) return false;
        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (i.resolveActivity(act.getPackageManager()) == null) return false;
        try {
            act.startActivity(i);
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    private void playYouTube(String videoId, String url, String query) {
        act.releaseAudioFocus();
        act.runOnUiThread(() -> {
            if (isInstalled(PKG_YOUTUBE)) {
                boolean launched = false;
                if (!videoId.isEmpty()) {
                    Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/watch?v=" + Uri.encode(videoId)));
                    i.setPackage(PKG_YOUTUBE);
                    launched = tryStart(i);
                } else if (url.startsWith("https://") || url.startsWith("http://")) {
                    Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                    i.setPackage(PKG_YOUTUBE);
                    launched = tryStart(i);
                } else if (!query.isEmpty()) {
                    Intent i = new Intent(Intent.ACTION_SEARCH);
                    i.setPackage(PKG_YOUTUBE);
                    i.putExtra(SearchManager.QUERY, query);
                    launched = tryStart(i);
                    if (!launched) {
                        Intent v = new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results?search_query=" + Uri.encode(query)));
                        v.setPackage(PKG_YOUTUBE);
                        launched = tryStart(v);
                    }
                } else {
                    launched = tryStart(act.getPackageManager().getLaunchIntentForPackage(PKG_YOUTUBE));
                }
                if (launched) return;
            }
            Intent fallback = new Intent(act, PlayerActivity.class);
            fallback.putExtra("query", query);
            fallback.putExtra("videoId", videoId);
            fallback.putExtra("url", url);
            act.startActivity(fallback);
        });
    }

    private void playYouTubeMusic(String videoId, String url, String query) {
        act.releaseAudioFocus();
        act.runOnUiThread(() -> {
            if (isInstalled(PKG_YT_MUSIC)) {
                boolean launched = false;
                if (!videoId.isEmpty()) {
                    Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse("https://music.youtube.com/watch?v=" + Uri.encode(videoId)));
                    i.setPackage(PKG_YT_MUSIC);
                    launched = tryStart(i);
                } else if (url.startsWith("https://") || url.startsWith("http://")) {
                    Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                    i.setPackage(PKG_YT_MUSIC);
                    launched = tryStart(i);
                } else if (!query.isEmpty()) {
                    Intent i = new Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH);
                    i.setPackage(PKG_YT_MUSIC);
                    i.putExtra(SearchManager.QUERY, query);
                    i.putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*");
                    launched = tryStart(i);
                    if (!launched) {
                        Intent v = new Intent(Intent.ACTION_VIEW, Uri.parse("https://music.youtube.com/search?q=" + Uri.encode(query)));
                        v.setPackage(PKG_YT_MUSIC);
                        launched = tryStart(v);
                    }
                } else {
                    launched = tryStart(act.getPackageManager().getLaunchIntentForPackage(PKG_YT_MUSIC));
                }
                if (launched) return;
            }
            String target = !videoId.isEmpty()
                ? "https://music.youtube.com/watch?v=" + Uri.encode(videoId)
                : (url.startsWith("https://") ? url : "https://music.youtube.com/search?q=" + Uri.encode(query));
            launchExternal(target);
        });
    }

    private void launchExternal(String url) {
        act.runOnUiThread(() -> {
            try {
                Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                act.startActivity(i);
            } catch (Exception ignored) {}
        });
    }

    private void setVolume(int pct) {
        AudioManager am = act.getSystemService(AudioManager.class);
        if (am == null) return;
        int c = Math.max(0, Math.min(100, pct));
        am.setStreamVolume(AudioManager.STREAM_MUSIC, (c * am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)) / 100, 0);
    }
}
