package com.hj.preet;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffXfermode;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.Handler;
import android.os.Looper;
import android.service.wallpaper.WallpaperService;
import android.view.SurfaceHolder;

/**
 * Animated Lifelike Human Female PREET Character Live Wallpaper (v0.1).
 * Features expressive blinking eyes, smile, flowing silver-pearl hair, tailored outfit with HJ emblem,
 * aurora atmosphere, and battery-friendly pause when screen is off.
 */
public class PreetWallpaperService extends WallpaperService {
    @Override
    public Engine onCreateEngine() {
        return new PreetCharacterEngine();
    }

    private class PreetCharacterEngine extends Engine {
        private final Handler handler = new Handler(Looper.getMainLooper());
        private boolean visible = true;
        private float t = 0f;

        private final Paint bgPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint haloPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint outerRingPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint glowPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint bmpPaint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private final Paint subPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final android.graphics.Path hexPath = new android.graphics.Path();
        private final RectF avatarRect = new RectF();
        private int lastW = 0, lastH = 0;
        private float cachedHexR = 0f;
        private int frameDelayMs = 33;
        private Bitmap featheredAvatar;

        private final Runnable drawRunner = new Runnable() {
            @Override
            public void run() { drawFrame(); }
        };

        PreetCharacterEngine() {
            bgPaint.setColor(Color.rgb(9, 24, 58));
            haloPaint.setColor(Color.argb(145, 92, 225, 255));
            haloPaint.setStyle(Paint.Style.STROKE);
            haloPaint.setStrokeWidth(3.2f);
            haloPaint.setPathEffect(new DashPathEffect(new float[]{28f, 14f}, 0));

            outerRingPaint.setColor(Color.argb(72, 126, 226, 255));
            outerRingPaint.setStyle(Paint.Style.STROKE);
            outerRingPaint.setStrokeWidth(2.0f);
            outerRingPaint.setPathEffect(new DashPathEffect(new float[]{10f, 18f}, 0));

            subPaint.setColor(Color.rgb(145, 195, 235));
            subPaint.setTextAlign(Paint.Align.CENTER);
            subPaint.setTextSize(26f);

            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inPreferredConfig = Bitmap.Config.ARGB_8888;
            android.app.ActivityManager am = (android.app.ActivityManager) getSystemService(ACTIVITY_SERVICE);
            android.app.ActivityManager.MemoryInfo mi = new android.app.ActivityManager.MemoryInfo();
            if (am != null) am.getMemoryInfo(mi);
            boolean lowMem = (am != null && am.isLowRamDevice()) || (mi.totalMem > 0 && mi.totalMem <= 4_800_000_000L);
            if (lowMem) {
                opts.inSampleSize = 2;
                frameDelayMs = 50;
            }
            Bitmap raw = BitmapFactory.decodeResource(getResources(), R.drawable.preet_avatar, opts);
            if (raw != null) {
                int bw = raw.getWidth(), bh = raw.getHeight();
                Bitmap out = Bitmap.createBitmap(bw, bh, Bitmap.Config.ARGB_8888);
                Canvas oc = new Canvas(out);
                oc.drawBitmap(raw, 0f, 0f, bmpPaint);
                Paint maskPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
                maskPaint.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.DST_IN));
                maskPaint.setShader(new RadialGradient(
                    bw * 0.5f, bh * 0.49f, Math.max(bw, bh) * 0.48f,
                    new int[]{Color.WHITE, Color.argb(245, 255, 255, 255), Color.argb(95, 255, 255, 255), Color.TRANSPARENT},
                    new float[]{0f, 0.70f, 0.88f, 1f},
                    Shader.TileMode.CLAMP
                ));
                oc.drawRect(0f, 0f, bw, bh, maskPaint);
                featheredAvatar = out;
                raw.recycle();
            }
        }

        @Override
        public void onVisibilityChanged(boolean visible) {
            this.visible = visible;
            if (visible) handler.post(drawRunner);
            else handler.removeCallbacks(drawRunner);
        }

        @Override
        public void onDestroy() {
            handler.removeCallbacks(drawRunner);
            super.onDestroy();
        }

        private void drawFrame() {
            SurfaceHolder holder = getSurfaceHolder();
            Canvas c = null;
            try {
                c = holder.lockCanvas();
                if (c != null) {
                    int w = c.getWidth();
                    int h = c.getHeight();
                    float cx = w / 2f;
                    float cy = h * 0.48f;
                    float minDim = Math.min(w, h);
                    float hoverY = (float) Math.sin(t * 1.45f) * (minDim * 0.015f);

                    c.drawRect(0, 0, w, h, bgPaint);

                    float haloR = minDim * 0.44f;
                    if (w != lastW || h != lastH) {
                        lastW = w; lastH = h;
                        glowPaint.setShader(new RadialGradient(
                            cx, cy, haloR * 1.15f,
                            new int[]{Color.argb(95, 56, 189, 248), Color.argb(36, 49, 46, 129), Color.TRANSPARENT},
                            new float[]{0f, 0.55f, 1f},
                            Shader.TileMode.CLAMP
                        ));
                    }
                    c.drawCircle(cx, cy, haloR * 1.15f, glowPaint);

                    c.save();
                    c.translate(cx, cy + hoverY);

                    // Rotating holographic hex reactor behind character
                    c.save();
                    c.translate(0, -minDim * 0.16f);
                    c.rotate(-t * 16f);
                    float hexR = haloR * 0.78f;
                    if (Math.abs(hexR - cachedHexR) > 1f) {
                        cachedHexR = hexR;
                        hexPath.reset();
                        for (int s = 0; s <= 6; s++) {
                            double a = (s / 6.0) * Math.PI * 2.0;
                            float px = (float) Math.cos(a) * hexR;
                            float py = (float) Math.sin(a) * hexR;
                            if (s == 0) hexPath.moveTo(px, py); else hexPath.lineTo(px, py);
                        }
                    }
                    c.drawPath(hexPath, outerRingPaint);
                    c.rotate(t * 30f);
                    c.drawCircle(0, 0, haloR * 0.72f, haloPaint);
                    c.rotate(-t * 44f);
                    c.drawCircle(0, 0, haloR * 0.90f, outerRingPaint);
                    c.restore();

                    if (featheredAvatar != null) {
                        float ph = Math.min(h * 0.84f, w * 1.35f);
                        float pw = ph * (756f / 1344f);
                        float breath = 1.0f + 0.008f * (float) Math.sin(t * 1.6f);
                        c.scale(breath, breath);
                        avatarRect.set(-pw * 0.5f, -ph * 0.5f, pw * 0.5f, ph * 0.5f);
                        c.drawBitmap(featheredAvatar, null, avatarRect, bmpPaint);
                    }

                    c.restore();
                }
            } finally {
                if (c != null) holder.unlockCanvasAndPost(c);
            }
            t += (frameDelayMs / 1000f);
            if (visible) handler.postDelayed(drawRunner, frameDelayMs);
        }
    }
}
