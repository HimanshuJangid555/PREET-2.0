package com.hj.preet;

import android.Manifest;
import android.app.Notification;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import android.telecom.TelecomManager;

import org.json.JSONObject;

import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Opt-in Notification Listener for Call / WhatsApp / Instagram call alerts during Busy Mode.
 * Only forwards caller title from call notifications to the owner's local PREET Core when enabled.
 */
public class PreetCallAndNotifService extends NotificationListenerService {
    public static volatile PreetCallAndNotifService instance;
    private static volatile long lastCallSentAt = 0L;
    private static volatile String lastCallKey = "";
    private static volatile long lastMsgSentAt = 0L;
    private static volatile String lastMsgKey = "";

    public static void postCallToCore(Context ctx, String callerName, String callerNumber, String sourceApp) {
        if (ctx == null) return;
        SharedPreferences prefs = ctx.getSharedPreferences("preet_prefs", MODE_PRIVATE);
        String coreUrl = prefs.getString("core_url", "").trim();
        if (coreUrl.isEmpty()) return;

        long now = System.currentTimeMillis();
        String key = (sourceApp + ":" + callerName + ":" + callerNumber).toLowerCase();
        if (key.equals(lastCallKey) && (now - lastCallSentAt) < 5000L) return;
        lastCallKey = key;
        lastCallSentAt = now;

        postJsonStatic(coreUrl.replaceAll("/+$", "") + "/api/v1/calls/incoming", new String[][]{
            {"caller_name", callerName == null || callerName.isEmpty() ? "Incoming Caller" : callerName},
            {"caller_number", callerNumber == null ? "" : callerNumber},
            {"source_app", sourceApp == null || sourceApp.isEmpty() ? "phone" : sourceApp}
        });
    }

    @Override
    public void onListenerConnected() {
        super.onListenerConnected();
        instance = this;
    }

    @Override
    public void onListenerDisconnected() {
        instance = null;
        super.onListenerDisconnected();
    }

    public boolean clearAllNotifications() {
        try {
            cancelAllNotifications();
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    public static boolean acceptRingingCall(Context ctx) {
        if (Build.VERSION.SDK_INT < 28) return false;
        if (ctx.checkSelfPermission(Manifest.permission.ANSWER_PHONE_CALLS) != PackageManager.PERMISSION_GRANTED) {
            return false;
        }
        try {
            TelecomManager tm = (TelecomManager) ctx.getSystemService(Context.TELECOM_SERVICE);
            if (tm == null) return false;
            tm.acceptRingingCall();
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    public static boolean rejectCall(Context ctx) {
        if (Build.VERSION.SDK_INT < 28) return false;
        if (ctx.checkSelfPermission(Manifest.permission.ANSWER_PHONE_CALLS) != PackageManager.PERMISSION_GRANTED) {
            return false;
        }
        try {
            TelecomManager tm = (TelecomManager) ctx.getSystemService(Context.TELECOM_SERVICE);
            if (tm == null) return false;
            return tm.endCall();
        } catch (Exception e) {
            return false;
        }
    }

    private static String safeExtra(Bundle extras, String key) {
        CharSequence cs = extras.getCharSequence(key);
        return cs == null ? "" : cs.toString().trim();
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        if (sbn == null) return;
        String pkg = sbn.getPackageName() == null ? "" : sbn.getPackageName().toLowerCase();
        if ("com.hj.preet".equals(pkg)) return;
        Notification notif = sbn.getNotification();
        if (notif == null || notif.extras == null) return;
        if ((notif.flags & Notification.FLAG_GROUP_SUMMARY) != 0) return;

        SharedPreferences prefs = getSharedPreferences("preet_prefs", MODE_PRIVATE);
        String coreUrl = prefs.getString("core_url", "").trim();
        if (coreUrl.isEmpty()) return;

        String category = notif.category != null ? notif.category : "";
        Bundle extras = notif.extras;
        String convTitle = safeExtra(extras, Notification.EXTRA_CONVERSATION_TITLE);
        String title = safeExtra(extras, Notification.EXTRA_TITLE);
        if (title.isEmpty()) title = convTitle.isEmpty() ? "Unknown" : convTitle;
        String bigText = safeExtra(extras, Notification.EXTRA_BIG_TEXT);
        String text = !bigText.isEmpty() ? bigText : safeExtra(extras, Notification.EXTRA_TEXT);
        if (text.isEmpty()) text = safeExtra(extras, Notification.EXTRA_SUB_TEXT);

        boolean isCallSource = pkg.contains("dialer") || pkg.contains("telecom") || pkg.contains("incallui")
                || pkg.contains("phone") || pkg.contains("whatsapp") || pkg.contains("instagram")
                || pkg.contains("telegram") || pkg.contains("truecaller");
        String lowText = text.toLowerCase();
        boolean looksLikeCall = Notification.CATEGORY_CALL.equals(category)
                || (isCallSource && (lowText.contains("incoming") || lowText.contains("calling") || lowText.contains("ringing") || lowText.contains("voice call") || lowText.contains("video call")));

        String sourceApp = pkg.contains("whatsapp") ? "whatsapp"
                : (pkg.contains("instagram") ? "instagram"
                : (pkg.contains("telegram") ? "telegram"
                : (pkg.contains("messaging") || pkg.contains("mms") || pkg.contains("sms") || pkg.contains("messages") ? "sms" : "phone")));

        if (looksLikeCall) {
            postCallToCore(getApplicationContext(), title, title, sourceApp);
            return;
        }

        boolean isMsgSource = pkg.contains("whatsapp") || pkg.contains("instagram") || pkg.contains("telegram")
                || pkg.contains("messaging") || pkg.contains("messages") || pkg.contains("mms")
                || pkg.contains("sms") || pkg.contains("orca") || pkg.contains("snapchat") || pkg.contains("facebook");
        boolean looksLikeMsg = Notification.CATEGORY_MESSAGE.equals(category) || (isMsgSource && !text.isEmpty());
        if (looksLikeMsg && !text.isEmpty()) {
            long now = System.currentTimeMillis();
            String msgKey = (sourceApp + ":" + title + ":" + text).toLowerCase();
            if (msgKey.equals(lastMsgKey) && (now - lastMsgSentAt) < 3000L) return;
            lastMsgKey = msgKey;
            lastMsgSentAt = now;
            postJson(coreUrl.replaceAll("/+$", "") + "/api/v1/messages/incoming", new String[][]{
                {"sender", title},
                {"preview", text.length() > 220 ? text.substring(0, 220) : text},
                {"source_app", sourceApp},
                {"device_id", "sonam-android"}
            });
            return;
        }

        // Forward all other non-system app notifications to unified desktop notification center
        boolean isSystemNoise = pkg.startsWith("com.android.systemui") || "android".equals(pkg) || pkg.contains("providers.downloads");
        if (!isSystemNoise && (!title.isEmpty() || !text.isEmpty())) {
            String appLabel = pkg.contains("facebook") ? "facebook"
                    : (pkg.contains("instagram") ? "instagram"
                    : (pkg.contains("gmail") || pkg.contains("gm") ? "gmail"
                    : (pkg.contains("whatsapp") ? "whatsapp" : sourceApp)));
            long now = System.currentTimeMillis();
            String nKey = (appLabel + ":" + title + ":" + text).toLowerCase();
            if (nKey.equals(lastMsgKey) && (now - lastMsgSentAt) < 3000L) return;
            lastMsgKey = nKey;
            lastMsgSentAt = now;
            postJson(coreUrl.replaceAll("/+$", "") + "/api/v1/notifications/ingest", new String[][]{
                {"source_node", "sonam"},
                {"category", category.isEmpty() ? "notification" : category},
                {"title", title},
                {"body", text.length() > 220 ? text.substring(0, 220) : text},
                {"sender", title},
                {"source_app", appLabel},
                {"device_id", "sonam-android"}
            });
        }
    }

    private void postJson(String endpoint, String[][] kvPairs) {
        postJsonStatic(endpoint, kvPairs);
    }

    private static void postJsonStatic(String endpoint, String[][] kvPairs) {
        new Thread(() -> {
            try {
                URL url = new URL(endpoint);
                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setConnectTimeout(3000);
                conn.setDoOutput(true);
                JSONObject body = new JSONObject();
                for (String[] kv : kvPairs) {
                    body.put(kv[0], kv[1]);
                }
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body.toString().getBytes("UTF-8"));
                }
                conn.getResponseCode();
            } catch (Exception ignored) {}
        }).start();
    }
}
