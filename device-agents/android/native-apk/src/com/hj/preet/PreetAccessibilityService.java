package com.hj.preet;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Path;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.DisplayMetrics;
import android.view.accessibility.AccessibilityEvent;

/**
 * PREET v2.0.0 Accessibility Service: executes user-authorized swipes, slides, scrolls,
 * and lock-screen action reliably on Android.
 */
public class PreetAccessibilityService extends AccessibilityService {
    public static volatile PreetAccessibilityService instance;
    private final Handler handler = new Handler(Looper.getMainLooper());

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {}

    @Override
    public void onInterrupt() {}

    @Override
    public void onDestroy() {
        instance = null;
        super.onDestroy();
    }

    public boolean lockPhone() {
        if (Build.VERSION.SDK_INT >= 28) {
            return performGlobalAction(GLOBAL_ACTION_LOCK_SCREEN);
        }
        return false;
    }

    public boolean goHome() {
        return performGlobalAction(GLOBAL_ACTION_HOME);
    }

    public boolean goBack() {
        return performGlobalAction(GLOBAL_ACTION_BACK);
    }

    public boolean performSwipeSequence(String direction, int count) {
        if (Build.VERSION.SDK_INT < 24) return false;
        int n = Math.max(1, Math.min(20, count));
        dispatchSingleSwipe(direction, n);
        return true;
    }

    private void dispatchSingleSwipe(String direction, int remaining) {
        if (remaining <= 0 || Build.VERSION.SDK_INT < 24) return;
        DisplayMetrics dm = getResources().getDisplayMetrics();
        float w = dm.widthPixels;
        float h = dm.heightPixels;
        float x1 = w * 0.5f, y1 = h * 0.5f, x2 = w * 0.5f, y2 = h * 0.5f;
        String dir = direction == null ? "left" : direction.toLowerCase();
        if ("left".equals(dir)) {
            x1 = w * 0.80f; x2 = w * 0.20f;
        } else if ("right".equals(dir)) {
            x1 = w * 0.20f; x2 = w * 0.80f;
        } else if ("up".equals(dir)) {
            y1 = h * 0.30f; y2 = h * 0.72f;
        } else {
            y1 = h * 0.72f; y2 = h * 0.30f;
        }
        Path p = new Path();
        p.moveTo(x1, y1);
        p.lineTo(x2, y2);
        GestureDescription.StrokeDescription stroke = new GestureDescription.StrokeDescription(p, 0, 170);
        GestureDescription gd = new GestureDescription.Builder().addStroke(stroke).build();
        dispatchGesture(gd, new GestureResultCallback() {
            @Override
            public void onCompleted(GestureDescription gestureDescription) {
                if (remaining > 1) {
                    handler.postDelayed(() -> dispatchSingleSwipe(direction, remaining - 1), 160);
                }
            }
        }, null);
    }
}
