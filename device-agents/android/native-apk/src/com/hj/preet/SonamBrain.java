package com.hj.preet;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationManager;
import android.app.WallpaperManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraManager;
import android.media.AudioManager;
import android.media.Ringtone;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.StatFs;
import android.os.SystemClock;
import android.provider.AlarmClock;
import android.provider.MediaStore;
import android.provider.Settings;
import android.view.KeyEvent;

import java.net.URLEncoder;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Clean, 100% offline command router & Android device controller for SONAM.
 */
public class SonamBrain {
    public interface Host {
        void speak(String text);
        void requestPermissionsIfNeeded();
        void onShutdownRequested();
        void forwardToPreet(String rawCmd);
    }

    private static final String PREFS = "preet_prefs";
    private final Activity act;
    private final Host host;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private boolean torchOn = false;

    public SonamBrain(Activity act, Host host) {
        this.act = act;
        this.host = host;
    }

    public void execute(String raw, String targetOverride, boolean fromRemote) {
        if (raw == null || raw.trim().isEmpty()) return;
        String lowRaw = raw.toLowerCase(Locale.ROOT).trim();
        String low = lowRaw
                .replaceAll("^(?:please|can you|could you|hey\\s+sonam|ok\\s+sonam|okay\\s+sonam|sonam|hey\\s+preet|preet|just)[\\s,.:;-]+", "")
                .replace("shlide", "slide").replace("swpie", "swipe")
                .replace("clik", "click").replace("previos", "previous")
                .trim();

        if (low.isEmpty()) {
            host.speak("Yes Sir, listening.");
            return;
        }

        // Cross-device routing ONLY when explicitly targeting PREET/Mac/PC/Windows/Laptop
        boolean explicitPreet = "preet".equals(targetOverride)
                || (!"sonam".equals(targetOverride) && lowRaw.matches(".*\\b(preet|preetx|laptop|mac|macbook|pc|desktop|computer|windows)\\b.*"));
        if (!fromRemote && explicitPreet) {
            host.forwardToPreet(raw);
            return;
        }

        // Call Accept / Reject / Ring
        if (low.contains("pick my call") || low.contains("answer call") || low.contains("accept call") || low.contains("call.accept")) {
            boolean ok = PreetCallAndNotifService.acceptRingingCall(act);
            host.speak(ok ? "Call accepted, Sir." : "Sir, grant Answer Phone Calls permission first.");
            return;
        }
        if (low.contains("decline call") || low.contains("reject call") || low.contains("cut call") || low.contains("call.reject")) {
            boolean ok = PreetCallAndNotifService.rejectCall(act);
            host.speak(ok ? "Call declined, Sir." : "Sir, grant Answer Phone Calls permission first.");
            return;
        }
        if (low.contains("ring phone") || low.contains("ring sonam") || low.equals("ring") || low.contains("find phone")) {
            ringPhone();
            return;
        }

        // Shutdown
        if (low.contains("shut down") || low.contains("shutdown") || low.contains("turn off sonam") || low.contains("quit sonam") || low.equals("quit")) {
            host.onShutdownRequested();
            return;
        }

        // Ringer Modes (Silent / Vibrate / Ring)
        if (low.contains("silent mode") || low.equals("silent") || low.contains("put phone on silent")) {
            setRingerMode(AudioManager.RINGER_MODE_SILENT);
            return;
        }
        if (low.contains("vibrate mode") || low.contains("vibration mode") || low.equals("vibrate")) {
            setRingerMode(AudioManager.RINGER_MODE_VIBRATE);
            return;
        }
        if (low.contains("ring mode") || low.contains("normal mode") || low.contains("sound on")) {
            setRingerMode(AudioManager.RINGER_MODE_NORMAL);
            return;
        }

        // Dial / Call
        if (low.startsWith("call ") || low.startsWith("dial ")) {
            dial(low.replaceFirst("^(?:call|dial)\\s+", "").trim());
            return;
        }

        // Flashlight / Torch
        if (low.contains("torch") || low.contains("flashlight") || low.contains("flash light")) {
            toggleTorch(!(low.contains("off") || low.contains("stop") || low.contains("close")));
            return;
        }

        // Wi-Fi / Bluetooth / Hotspot
        if (low.contains("wifi") || low.contains("wi-fi")) {
            act.startActivity(new Intent(Build.VERSION.SDK_INT >= 29 ? Settings.Panel.ACTION_WIFI : Settings.ACTION_WIFI_SETTINGS));
            host.speak("Opened Wi-Fi controls, Sir.");
            return;
        }
        if (low.contains("bluetooth")) {
            act.startActivity(new Intent(Settings.ACTION_BLUETOOTH_SETTINGS));
            host.speak("Opened Bluetooth settings, Sir.");
            return;
        }
        if (low.contains("hotspot")) {
            act.startActivity(new Intent(Settings.ACTION_WIRELESS_SETTINGS));
            host.speak("Opened Hotspot settings, Sir.");
            return;
        }

        // Volume / Brightness
        if (low.contains("volume") || low.contains("sound") || low.contains("mute")) {
            handleVolume(low, extractCount(low, 2, 10));
            return;
        }
        if (low.contains("brightness")) {
            handleBrightness(low);
            return;
        }

        // Media
        if (low.equals("play") || low.equals("pause") || low.contains("pause music") || low.contains("play music")) {
            dispatchMediaKey(KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE);
            return;
        }
        if (low.contains("next")) {
            dispatchMediaKey(KeyEvent.KEYCODE_MEDIA_NEXT);
            return;
        }
        if (low.contains("previous") || low.contains("prev")) {
            dispatchMediaKey(KeyEvent.KEYCODE_MEDIA_PREVIOUS);
            return;
        }

        // Lock & Gestures
        if (low.contains("lock") && !low.contains("unlock")) {
            PreetAccessibilityService acc = PreetAccessibilityService.instance;
            if (acc != null && acc.lockPhone()) {
                host.speak("Phone locked, Sir.");
            } else {
                act.startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
                host.speak("Please enable Accessibility service to lock phone, Sir.");
            }
            return;
        }
        if (low.contains("slide") || low.contains("swipe") || low.contains("scroll")) {
            String dir = low.contains("right") ? "right" : (low.contains("up") ? "up" : (low.contains("down") ? "down" : "left"));
            int count = extractCount(low, 1, 20);
            PreetAccessibilityService acc = PreetAccessibilityService.instance;
            if (acc != null && acc.performSwipeSequence(dir, count)) {
                host.speak("Done, Sir.");
            } else {
                act.startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
                host.speak("Please enable Accessibility service for gestures, Sir.");
            }
            return;
        }

        // Wallpaper & Camera
        if (low.contains("wallpaper")) {
            openWallpaperChooser();
            host.speak("Tap Set Wallpaper to apply animated character wallpaper, Sir.");
            return;
        }
        if (low.contains("camera") || low.contains("photo") || low.contains("selfie")) {
            if (act.checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
                host.speak("Sir, please grant Camera permission.");
                host.requestPermissionsIfNeeded();
                return;
            }
            Intent cam = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            if (cam.resolveActivity(act.getPackageManager()) != null) {
                act.startActivity(cam);
                host.speak("Opened Camera, Sir.");
            } else {
                host.speak("Camera app unavailable, Sir.");
            }
            return;
        }

        // Notifications clear
        if (low.contains("notification") && (low.contains("clear") || low.contains("clean") || low.contains("remove"))) {
            PreetCallAndNotifService nSvc = PreetCallAndNotifService.instance;
            if (nSvc != null && nSvc.clearAllNotifications()) {
                host.speak("Cleared notifications, Sir.");
            } else {
                act.startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));
                host.speak("Please enable Notification Access first, Sir.");
            }
            return;
        }

        // Search (Google / YouTube)
        if (low.contains("search ") || low.startsWith("google ") || low.startsWith("youtube ")) {
            String q = low.replaceAll("\\b(open|launch|chrome|youtube|google|search|find|on|for)\\b", "").trim();
            if (!q.isEmpty()) {
                try {
                    String enc = URLEncoder.encode(q, "UTF-8");
                    String url = low.contains("youtube") ? ("https://www.youtube.com/results?search_query=" + enc) : ("https://www.google.com/search?q=" + enc);
                    act.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
                    host.speak("Searching for " + q + ", Sir.");
                } catch (Exception e) {
                    host.speak("Couldn't open search, Sir.");
                }
                return;
            }
        }

        // Open Installed App
        if (low.startsWith("open ") || low.startsWith("launch ")) {
            openApp(low.replaceFirst("^(?:open|launch)\\s+", "").trim());
            return;
        }

        // Alarm
        if (low.contains("alarm")) {
            Matcher am = Pattern.compile("(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm)?").matcher(low);
            int hr = 7, min = 0;
            if (am.find()) {
                hr = Integer.parseInt(am.group(1));
                min = am.group(2) != null ? Integer.parseInt(am.group(2)) : 0;
                String mer = am.group(3) != null ? am.group(3) : "";
                if ("pm".equals(mer) && hr < 12) hr += 12;
                if ("am".equals(mer) && hr == 12) hr = 0;
            }
            try {
                act.startActivity(new Intent(AlarmClock.ACTION_SET_ALARM)
                        .putExtra(AlarmClock.EXTRA_HOUR, Math.max(0, Math.min(23, hr)))
                        .putExtra(AlarmClock.EXTRA_MINUTES, Math.max(0, Math.min(59, min)))
                        .putExtra(AlarmClock.EXTRA_MESSAGE, "SONAM Alarm")
                        .putExtra(AlarmClock.EXTRA_SKIP_UI, true));
                host.speak("Alarm set for " + String.format(Locale.US, "%02d:%02d", hr, min) + ", Sir.");
            } catch (Exception e) {
                host.speak("Couldn't set alarm, Sir.");
            }
            return;
        }

        // Battery & Storage
        if (low.contains("battery") || low.contains("storage") || low.contains("status")) {
            BatteryManager bm = (BatteryManager) act.getSystemService(Context.BATTERY_SERVICE);
            int pct = bm != null ? bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) : -1;
            double freeGb = 0.0;
            try {
                StatFs sf = new StatFs(Environment.getDataDirectory().getPath());
                freeGb = Math.round((sf.getAvailableBytes() / (1024.0 * 1024.0 * 1024.0)) * 10.0) / 10.0;
            } catch (Exception ignored) {}
            host.speak("Battery is " + pct + " percent and " + freeGb + " GB storage is free, Sir.");
            return;
        }

        // Time, Date, Day, Identity, Conversational
        if (low.contains("time") || low.contains("baje") || low.contains("clock")) {
            host.speak("Sir, it's " + new SimpleDateFormat("h:mm a", Locale.US).format(new Date()) + " right now.");
            return;
        }
        if (low.contains("date") || low.contains("what day") || low.contains("which day") || low.contains("day today") || low.equals("today")) {
            host.speak("Today is " + new SimpleDateFormat("EEEE, MMMM d, yyyy", Locale.US).format(new Date()) + ", Sir.");
            return;
        }
        if (low.contains("who created") || low.contains("creator") || low.contains("who made") || low.contains("himanshu sharma") || low.contains("who built") || low.contains("who are you") || low.contains("your name")) {
            host.speak("Himanshu Sharma created me, Sir.");
            return;
        }
        if (low.contains("morning")) {
            host.speak("Good morning, " + ownerName() + "!");
            return;
        }
        if (low.contains("afternoon")) {
            host.speak("Good afternoon, " + ownerName() + "!");
            return;
        }
        if (low.contains("evening")) {
            host.speak("Good evening, " + ownerName() + "!");
            return;
        }
        if (low.contains("good night") || low.equals("night")) {
            host.speak("Good night, " + ownerName() + "!");
            return;
        }
        if (low.contains("bye") || low.contains("goodbye")) {
            host.speak("Goodbye, Sir.");
            return;
        }
        if (low.contains("thank")) {
            host.speak("Anytime, Sir.");
            return;
        }
        if (low.contains("how are you")) {
            host.speak("Ready for your commands, Sir.");
            return;
        }
        if (low.contains("hello") || low.equals("hi") || low.equals("hey")) {
            host.speak("Hello " + ownerName() + "! How can I help?");
            return;
        }

        host.speak("Sorry Sir, I can't do that.");
    }

    public void openWallpaperChooser() {
        try {
            Intent intent = new Intent(WallpaperManager.ACTION_CHANGE_LIVE_WALLPAPER);
            intent.putExtra(WallpaperManager.EXTRA_LIVE_WALLPAPER_COMPONENT,
                    new ComponentName(act, PreetWallpaperService.class));
            act.startActivity(intent);
        } catch (Exception e) {
            act.startActivity(new Intent(WallpaperManager.ACTION_LIVE_WALLPAPER_CHOOSER));
        }
    }

    private String ownerName() {
        SharedPreferences prefs = act.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        return prefs.getString("owner_first_name", "Himanshu");
    }

    private void setRingerMode(int mode) {
        try {
            NotificationManager nm = (NotificationManager) act.getSystemService(Context.NOTIFICATION_SERVICE);
            if (mode == AudioManager.RINGER_MODE_SILENT && Build.VERSION.SDK_INT >= 23 && nm != null && !nm.isNotificationPolicyAccessGranted()) {
                act.startActivity(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS));
                host.speak("Please grant Do Not Disturb access for silent mode, Sir.");
                return;
            }
            AudioManager am = (AudioManager) act.getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                am.setRingerMode(mode);
                String label = mode == AudioManager.RINGER_MODE_SILENT ? "silent"
                        : (mode == AudioManager.RINGER_MODE_VIBRATE ? "vibrate" : "ring");
                host.speak("Phone set to " + label + " mode, Sir.");
            }
        } catch (SecurityException se) {
            act.startActivity(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS));
            host.speak("Please allow Do Not Disturb access first, Sir.");
        } catch (Exception e) {
            host.speak("Couldn't change ringer mode, Sir.");
        }
    }

    private void dial(String target) {
        if (target.isEmpty()) {
            host.speak("Who should I call, Sir?");
            return;
        }
        String digits = target.replaceAll("[^0-9+*#]", "");
        if (digits.length() >= 3) {
            boolean granted = act.checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED;
            act.startActivity(new Intent(granted ? Intent.ACTION_CALL : Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(digits))));
            host.speak((granted ? "Calling " : "Dialing ") + digits + ", Sir.");
        } else {
            act.startActivity(new Intent(Intent.ACTION_DIAL));
            host.speak("Opened Phone dialer, Sir.");
        }
    }

    private void toggleTorch(boolean on) {
        try {
            CameraManager cm = (CameraManager) act.getSystemService(Context.CAMERA_SERVICE);
            if (cm != null) {
                for (String id : cm.getCameraIdList()) {
                    Boolean flash = cm.getCameraCharacteristics(id).get(CameraCharacteristics.FLASH_INFO_AVAILABLE);
                    if (Boolean.TRUE.equals(flash)) {
                        cm.setTorchMode(id, on);
                        torchOn = on;
                        host.speak("Flashlight turned " + (on ? "on" : "off") + ", Sir.");
                        return;
                    }
                }
            }
        } catch (Exception ignored) {}
        host.speak("Flashlight unavailable, Sir.");
    }

    private void handleVolume(String low, int steps) {
        AudioManager am = (AudioManager) act.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) return;
        if (low.contains("mute")) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI);
            host.speak("Muted media, Sir.");
            return;
        }
        int dir = low.contains("down") || low.contains("low") ? AudioManager.ADJUST_LOWER : AudioManager.ADJUST_RAISE;
        for (int i = 0; i < steps; i++) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, dir, i == 0 ? AudioManager.FLAG_SHOW_UI : 0);
        }
        host.speak("Volume " + (dir == AudioManager.ADJUST_RAISE ? "increased" : "decreased") + ", Sir.");
    }

    private void handleBrightness(String low) {
        if (!Settings.System.canWrite(act)) {
            act.startActivity(new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + act.getPackageName())));
            host.speak("Please allow Modify System Settings for brightness, Sir.");
            return;
        }
        try {
            int cur = Settings.System.getInt(act.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, 128);
            int next = low.contains("down") || low.contains("dim") ? Math.max(20, cur - 55) : Math.min(255, cur + 55);
            Matcher m = Pattern.compile("\\b(\\d{1,3})\\b").matcher(low);
            if (m.find()) {
                int pct = Math.max(5, Math.min(100, Integer.parseInt(m.group(1))));
                next = Math.round(pct * 2.55f);
            }
            Settings.System.putInt(act.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL);
            Settings.System.putInt(act.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, next);
            host.speak("Brightness updated, Sir.");
        } catch (Exception e) {
            host.speak("Couldn't change brightness, Sir.");
        }
    }

    private void dispatchMediaKey(int keyCode) {
        AudioManager am = (AudioManager) act.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) return;
        long now = SystemClock.uptimeMillis();
        am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN, keyCode, 0));
        am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_UP, keyCode, 0));
        host.speak("Done, Sir.");
    }

    private void openApp(String query) {
        if (query.isEmpty()) {
            host.speak("Which app should I open, Sir?");
            return;
        }
        PackageManager pm = act.getPackageManager();
        Intent main = new Intent(Intent.ACTION_MAIN);
        main.addCategory(Intent.CATEGORY_LAUNCHER);
        List<ResolveInfo> apps = pm.queryIntentActivities(main, 0);
        String q = query.toLowerCase(Locale.ROOT);
        for (ResolveInfo ri : apps) {
            String label = ri.loadLabel(pm).toString().toLowerCase(Locale.ROOT);
            if (label.contains(q) || ri.activityInfo.packageName.toLowerCase(Locale.ROOT).contains(q)) {
                Intent launch = pm.getLaunchIntentForPackage(ri.activityInfo.packageName);
                if (launch != null) {
                    act.startActivity(launch);
                    host.speak("Opening " + ri.loadLabel(pm) + ", Sir.");
                    return;
                }
            }
        }
        host.speak("App not found: " + query + ", Sir.");
    }

    private void ringPhone() {
        try {
            Uri uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE);
            Ringtone r = RingtoneManager.getRingtone(act, uri);
            if (r != null) {
                r.play();
                handler.postDelayed(r::stop, 3500);
            }
            host.speak("Ringing phone, Sir.");
        } catch (Exception e) {
            host.speak("Couldn't ring phone, Sir.");
        }
    }

    private int extractCount(String text, int defVal, int cap) {
        Matcher m = Pattern.compile("\\b(\\d{1,2})\\b").matcher(text);
        if (m.find()) {
            try { return Math.max(1, Math.min(cap, Integer.parseInt(m.group(1)))); } catch (Exception ignored) {}
        }
        return defVal;
    }
}
