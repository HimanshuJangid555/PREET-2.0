package com.hj.preet;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.provider.ContactsContract;
import android.telephony.TelephonyManager;

/**
 * Mirrors cellular incoming calls to PREET Desktop immediately via PHONE_STATE broadcast
 * even if Notification Access hasn't been enabled yet.
 */
public class PhoneCallReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null || intent == null) return;
        if (!TelephonyManager.ACTION_PHONE_STATE_CHANGED.equals(intent.getAction())) return;
        String state = intent.getStringExtra(TelephonyManager.EXTRA_STATE);
        if (!TelephonyManager.EXTRA_STATE_RINGING.equals(state)) return;

        String rawNum = intent.getStringExtra(TelephonyManager.EXTRA_INCOMING_NUMBER);
        String number = (rawNum != null && !rawNum.trim().isEmpty()) ? rawNum.trim() : "Incoming Call";
        String callerName = number;
        if (rawNum != null && !rawNum.trim().isEmpty()) {
            try {
                Uri uri = Uri.withAppendedPath(ContactsContract.PhoneLookup.CONTENT_FILTER_URI, Uri.encode(number));
                try (Cursor c = context.getContentResolver().query(uri, new String[]{ContactsContract.PhoneLookup.DISPLAY_NAME}, null, null, null)) {
                    if (c != null && c.moveToFirst()) {
                        String disp = c.getString(0);
                        if (disp != null && !disp.trim().isEmpty()) callerName = disp.trim();
                    }
                }
            } catch (Exception ignored) {}
        }
        PreetCallAndNotifService.postCallToCore(context.getApplicationContext(), callerName, number, "phone");
    }
}
