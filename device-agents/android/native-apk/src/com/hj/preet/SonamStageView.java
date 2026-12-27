package com.hj.preet;

import android.app.ActivityManager;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.DashPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffXfermode;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.view.View;

/**
 * Lightweight, 3GB-RAM-safe holographic character stage.
 * Zero per-frame Shader/Path/RectF allocations; pauses cleanly in onPause().
 */
public class SonamStageView extends View {
    private float t = 0f;
    private int frameDelayMs = 33;
    private boolean lowRamPhone = false;
    private boolean visible = true;
    private boolean halted = false;
    private boolean listening = false;
    private boolean speaking = false;
    private boolean running = false;

    private int lastW = 0, lastH = 0, lastAccent = 0;
    private float cachedHexR = 0f;
    private final Path hexPath = new Path();
    private final RectF avatarRect = new RectF();

    private final Paint bg = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint halo = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint outerRing = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint glow = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint bmpPaint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint eqPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private Bitmap featheredAvatar;

    private final Runnable ticker = new Runnable() {
        @Override
        public void run() {
            if (!running) return;
            t += (frameDelayMs / 1000f);
            invalidate();
            postDelayed(this, frameDelayMs);
        }
    };

    public SonamStageView(Context ctx) {
        super(ctx);
        bg.setColor(Color.rgb(6, 16, 42));
        halo.setStyle(Paint.Style.STROKE);
        halo.setStrokeWidth(3.0f);
        halo.setPathEffect(new DashPathEffect(new float[]{28f, 14f}, 0));

        outerRing.setColor(Color.argb(78, 126, 226, 255));
        outerRing.setStyle(Paint.Style.STROKE);
        outerRing.setStrokeWidth(2.0f);
        outerRing.setPathEffect(new DashPathEffect(new float[]{10f, 18f}, 0));

        eqPaint.setStrokeWidth(2.4f);

        ActivityManager am = (ActivityManager) ctx.getSystemService(Context.ACTIVITY_SERVICE);
        ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
        if (am != null) am.getMemoryInfo(mi);
        lowRamPhone = (am != null && am.isLowRamDevice()) || (mi.totalMem > 0 && mi.totalMem <= 4_800_000_000L);

        BitmapFactory.Options opts = new BitmapFactory.Options();
        opts.inPreferredConfig = Bitmap.Config.ARGB_8888;
        if (lowRamPhone) {
            opts.inSampleSize = 2;
            frameDelayMs = 50;
        }
        Bitmap raw = BitmapFactory.decodeResource(getResources(), R.drawable.preet_avatar, opts);
        if (raw != null) {
            int bw = raw.getWidth(), bh = raw.getHeight();
            Bitmap out = Bitmap.createBitmap(bw, bh, Bitmap.Config.ARGB_8888);
            Canvas oc = new Canvas(out);
            oc.drawBitmap(raw, 0f, 0f, bmpPaint);
            Paint mask = new Paint(Paint.ANTI_ALIAS_FLAG);
            mask.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.DST_IN));
            mask.setShader(new RadialGradient(
                    bw * 0.5f, bh * 0.49f, Math.max(bw, bh) * 0.48f,
                    new int[]{Color.WHITE, Color.argb(245, 255, 255, 255), Color.argb(95, 255, 255, 255), Color.TRANSPARENT},
                    new float[]{0f, 0.72f, 0.90f, 1f},
                    Shader.TileMode.CLAMP
            ));
            oc.drawRect(0f, 0f, bw, bh, mask);
            featheredAvatar = out;
            raw.recycle();
        }
        startTicker();
    }

    public void setVisualState(boolean visible, boolean halted, boolean listening, boolean speaking) {
        this.visible = visible;
        this.halted = halted;
        this.listening = listening;
        this.speaking = speaking;
    }

    public void startTicker() {
        if (!running) {
            running = true;
            post(ticker);
        }
    }

    public void stopTicker() {
        running = false;
        removeCallbacks(ticker);
    }

    @Override
    protected void onDraw(Canvas c) {
        int w = getWidth();
        int h = getHeight();
        c.drawRect(0, 0, w, h, bg);
        if (!visible || w <= 0 || h <= 0) return;

        float cx = w / 2f;
        float cy = h * 0.46f;
        float minDim = Math.min(w, h);
        float hoverY = (float) Math.sin(t * 1.4f) * (minDim * 0.011f);

        int accent = halted ? Color.rgb(244, 63, 94) : (listening ? Color.rgb(74, 222, 128) : Color.rgb(92, 225, 255));
        halo.setColor(Color.argb(135, Color.red(accent), Color.green(accent), Color.blue(accent)));

        float haloR = minDim * 0.43f;
        if (w != lastW || h != lastH || accent != lastAccent) {
            lastW = w;
            lastH = h;
            lastAccent = accent;
            glow.setShader(new RadialGradient(
                    cx, cy, haloR * 1.18f,
                    new int[]{Color.argb(95, Color.red(accent), Color.green(accent), Color.blue(accent)), Color.argb(30, 49, 46, 129), Color.TRANSPARENT},
                    new float[]{0f, 0.55f, 1f},
                    Shader.TileMode.CLAMP
            ));
        }
        c.drawCircle(cx, cy, haloR * 1.18f, glow);

        c.save();
        c.translate(cx, cy + hoverY);

        c.save();
        c.translate(0, -minDim * 0.24f);

        c.save();
        c.rotate(-t * 16f);
        float hexR = haloR * 0.62f;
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
        c.drawPath(hexPath, outerRing);
        c.restore();

        if (!lowRamPhone || speaking || listening) {
            float boost = speaking ? 1.0f : (listening ? 0.45f : 0.12f);
            float baseR = haloR * 0.70f;
            eqPaint.setColor(accent);
            int bars = lowRamPhone ? 24 : 36;
            for (int b = 0; b < bars; b++) {
                double ang = (b / (double) bars) * Math.PI * 2.0 - t * 0.6;
                float len = minDim * 0.010f + boost * minDim * 0.038f * Math.abs((float) Math.sin(t * 7f + b * 0.8f));
                c.drawLine(
                        (float) Math.cos(ang) * baseR, (float) Math.sin(ang) * baseR,
                        (float) Math.cos(ang) * (baseR + len), (float) Math.sin(ang) * (baseR + len),
                        eqPaint
                );
            }
        }

        c.rotate(t * 22f);
        c.drawCircle(0, 0, haloR * 0.54f, halo);
        c.rotate(-t * 42f);
        c.drawCircle(0, 0, haloR * 0.68f, outerRing);
        c.rotate(t * 58f);
        c.drawCircle(0, 0, haloR * 0.80f, outerRing);
        c.restore();

        if (featheredAvatar != null) {
            float ph = Math.min(h * 0.80f, w * 1.48f);
            float pw = ph * (756f / 1344f);
            c.save();
            float sway = (float) Math.sin(t * 0.9f) * 1.15f + (speaking ? (float) Math.sin(t * 4.5f) * 0.6f : 0f);
            float breath = 1.0f + (speaking ? 0.015f * Math.abs((float) Math.sin(t * 7f)) : 0.008f * (float) Math.sin(t * 1.6f));
            c.rotate(sway);
            c.scale(breath, breath);
            avatarRect.set(-pw * 0.5f, -ph * 0.5f, pw * 0.5f, ph * 0.5f);
            c.drawBitmap(featheredAvatar, null, avatarRect, bmpPaint);
            c.restore();
        }
        c.restore();
    }
}
