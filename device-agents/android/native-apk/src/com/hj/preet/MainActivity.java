package com.hj.preet;

import android.Manifest;
import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.WallpaperManager;
import android.content.ClipboardManager;
import android.content.ClipData;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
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
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraManager;
import android.media.AudioManager;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.StatFs;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.provider.Settings;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.text.InputType;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URLEncoder;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * HJ · PREET v2.0.0 Android Companion App:
 * - Warm human innocent-faced uniformed PREET character
 * - Continuous voice recognition loop (never gets stuck after 1 command)
 * - Smart > 1 min idle standby wake ("PREET"), direct commands during regular use
 * - Quantified NLU ("slide 4 times left", "click 4 photos", "next 3", "previous 2", "lock phone")
 */
public class MainActivity extends Activity {
    private static final int REQ_VOICE = 1001;
    private static final int REQ_PERMS = 1002;
    private static final String CHANNEL_ID = "hj_preet_alerts";
    private static final String PREFS = "preet_prefs";

    private TextView captionView;
    private TextView statusPill;
    private TextView linkChip;
    private TextView targetPill;
    private LinearLayout settingsPanel;
    private EditText textCommandInput;
    private String targetOverride = "auto"; // auto | sonam | preet
    private TextToSpeech tts;
    private SpeechRecognizer speechRecognizer;
    private final ArrayList<String> readerChunks = new ArrayList<>();
    private int readerIndex = 0;
    private boolean readerActive = false;
    private boolean readerPaused = false;

    private boolean halted = false;
    private boolean continuousMic = true;
    private boolean characterVisible = true;
    private boolean isListening = false;
    private boolean isSpeaking = false;
    private volatile boolean ttsReady = false;
    private final Runnable ttsTimeoutRunnable = this::onSpeechFinished;
    private boolean torchOn = false;
    private ServerSocket remoteServerSocket = null;
    private volatile boolean remoteServerRunning = false;
    private long lastActivityAt = System.currentTimeMillis();
    private long lastSpeechEndedAt = 0L;
    private String lastSpokenText = "";
    private TextView liveInfoDetailsView;
    private String visualState = "idle";
    private String activeAxis = "";
    private String activeAxisDir = "down";
    private final ArrayList<String[]> lastSearchItems = new ArrayList<>();

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Set<String> seenAlerts = new HashSet<>();
    private final java.util.concurrent.atomic.AtomicBoolean discoveringLan = new java.util.concurrent.atomic.AtomicBoolean(false);
    private final java.util.concurrent.atomic.AtomicBoolean hbInFlight = new java.util.concurrent.atomic.AtomicBoolean(false);
    private CharacterStageView stageView;

    private class CharacterStageView extends View {
        private float t = 0f;
        private int frameDelayMs = 33;
        private boolean lowRamPhone = false;
        private int lastW = 0, lastH = 0, lastAccent = 0;
        private float cachedHexR = 0f;
        private final android.graphics.Path hexPath = new android.graphics.Path();
        private final RectF avatarRect = new RectF();
        private final Paint bg = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint halo = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint outerRing = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint glow = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint bmpPaint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private final Paint core = new Paint(Paint.ANTI_ALIAS_FLAG);
        private Bitmap featheredAvatar;
        private boolean stageRunning = false;

        CharacterStageView(Context ctx) {
            super(ctx);
            bg.setColor(Color.rgb(9, 24, 58));
            halo.setColor(Color.argb(145, 92, 225, 255));
            halo.setStyle(Paint.Style.STROKE);
            halo.setStrokeWidth(3.2f);
            halo.setPathEffect(new DashPathEffect(new float[]{28f, 14f}, 0));
            outerRing.setColor(Color.argb(72, 126, 226, 255));
            outerRing.setStyle(Paint.Style.STROKE);
            outerRing.setStrokeWidth(2.0f);
            outerRing.setPathEffect(new DashPathEffect(new float[]{10f, 18f}, 0));
            core.setColor(Color.rgb(125, 225, 255));

            BitmapFactory.Options bOpts = new BitmapFactory.Options();
            android.app.ActivityManager actMgr = (android.app.ActivityManager) ctx.getSystemService(Context.ACTIVITY_SERVICE);
            android.app.ActivityManager.MemoryInfo mi = new android.app.ActivityManager.MemoryInfo();
            if (actMgr != null) actMgr.getMemoryInfo(mi);
            lowRamPhone = (actMgr != null && actMgr.isLowRamDevice()) || (mi.totalMem > 0 && mi.totalMem <= 4_800_000_000L);
            if (lowRamPhone) {
                bOpts.inSampleSize = 2;
                frameDelayMs = 50;
            }
            Bitmap raw = BitmapFactory.decodeResource(getResources(), R.drawable.preet_avatar, bOpts);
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
                        new float[]{0f, 0.72f, 0.90f, 1f},
                        Shader.TileMode.CLAMP
                ));
                oc.drawRect(0f, 0f, bw, bh, maskPaint);
                featheredAvatar = out;
                raw.recycle();
            }
            startTicker();
        }

        void startTicker() {
            if (!stageRunning) {
                stageRunning = true;
                post(ticker);
            }
        }

        void stopTicker() {
            stageRunning = false;
            removeCallbacks(ticker);
        }

        private final Runnable ticker = new Runnable() {
            @Override
            public void run() {
                if (!stageRunning) return;
                t += (frameDelayMs / 1000f);
                invalidate();
                postDelayed(this, frameDelayMs);
            }
        };

        @Override
        protected void onDraw(Canvas c) {
            int w = getWidth();
            int h = getHeight();
            c.drawRect(0, 0, w, h, bg);
            if (!characterVisible) return;

            float cx = w / 2f;
            float cy = h * 0.46f;
            float minDim = Math.min(w, h);
            float hoverY = (float) Math.sin(t * 1.4f) * (minDim * 0.011f);

            int accentRgb = halted ? Color.rgb(244, 63, 94) : (isListening ? Color.rgb(74, 222, 128) : Color.rgb(126, 226, 255));
            halo.setColor(Color.argb(130, Color.red(accentRgb), Color.green(accentRgb), Color.blue(accentRgb)));

            float haloR = minDim * 0.43f;
            if (w != lastW || h != lastH || accentRgb != lastAccent) {
                lastW = w; lastH = h; lastAccent = accentRgb;
                glow.setShader(new RadialGradient(
                        cx, cy, haloR * 1.18f,
                        new int[]{Color.argb(95, Color.red(accentRgb), Color.green(accentRgb), Color.blue(accentRgb)), Color.argb(30, 49, 46, 129), Color.TRANSPARENT},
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

            if (!lowRamPhone || isSpeaking || isListening) {
                float voiceBoost = isSpeaking ? 1.0f : (isListening ? 0.45f : 0.12f);
                float eqBaseR = haloR * 0.70f;
                core.setColor(accentRgb);
                core.setStrokeWidth(2.4f);
                int bars = lowRamPhone ? 24 : 36;
                for (int b = 0; b < bars; b++) {
                    double ang = (b / (double) bars) * Math.PI * 2.0 - t * 0.6;
                    float barLen = minDim * 0.010f + voiceBoost * minDim * 0.040f * Math.abs((float) Math.sin(t * 7f + b * 0.8f));
                    c.drawLine(
                        (float) Math.cos(ang) * eqBaseR, (float) Math.sin(ang) * eqBaseR,
                        (float) Math.cos(ang) * (eqBaseR + barLen), (float) Math.sin(ang) * (eqBaseR + barLen),
                        core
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
                float swayDeg = (float) Math.sin(t * 0.9f) * 1.15f + (isSpeaking ? (float) Math.sin(t * 4.5f) * 0.6f : 0f);
                float breathScale = 1.0f + (isSpeaking ? 0.015f * Math.abs((float) Math.sin(t * 7f)) : 0.008f * (float) Math.sin(t * 1.6f));
                c.rotate(swayDeg);
                c.scale(breathScale, breathScale);
                avatarRect.set(-pw * 0.5f, -ph * 0.5f, pw * 0.5f, ph * 0.5f);
                c.drawBitmap(featheredAvatar, null, avatarRect, bmpPaint);
                c.restore();
            }
            c.restore();
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        continuousMic = prefs.getBoolean("continuous_mic", true);
        characterVisible = prefs.getBoolean("character_visible", true);
        halted = prefs.getBoolean("manual_shutdown", false);

        createNotificationChannel();
        buildCleanCharacterUi();
        initFemaleTts();
        initContinuousSpeechRecognizer();
        requestMinimalPermissions();
        startAlertPolling();
        startHeartbeatLoop();
        startRemoteCommandServer();
        if (prefs.getString("core_url", "").trim().isEmpty()) {
            discoverPreetCoreOnLan(null);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (stageView != null) stageView.startTicker();
        refreshLiveInfoPanel();
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                && continuousMic && !halted && !isListening && !isSpeaking) {
            handler.postDelayed(this::startVoiceInput, 650);
        }
    }

    @Override
    protected void onPause() {
        stopListeningSync();
        if (stageView != null) stageView.stopTicker();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        remoteServerRunning = false;
        if (remoteServerSocket != null) {
            try { remoteServerSocket.close(); } catch (Exception ignored) {}
        }
        if (speechRecognizer != null) {
            try { speechRecognizer.destroy(); } catch (Exception ignored) {}
        }
        if (tts != null) {
            try { tts.shutdown(); } catch (Exception ignored) {}
        }
        super.onDestroy();
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "HJ PREET Alerts", NotificationManager.IMPORTANCE_HIGH);
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null) nm.createNotificationChannel(ch);
        }
    }

    private void requestMinimalPermissions() {
        ArrayList<String> perms = new ArrayList<>();
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED)
            perms.add(Manifest.permission.CAMERA);
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED)
            perms.add(Manifest.permission.RECORD_AUDIO);
        if (checkSelfPermission(Manifest.permission.READ_PHONE_STATE) != PackageManager.PERMISSION_GRANTED)
            perms.add(Manifest.permission.READ_PHONE_STATE);
        if (checkSelfPermission(Manifest.permission.READ_CALL_LOG) != PackageManager.PERMISSION_GRANTED)
            perms.add(Manifest.permission.READ_CALL_LOG);
        if (checkSelfPermission(Manifest.permission.CALL_PHONE) != PackageManager.PERMISSION_GRANTED)
            perms.add(Manifest.permission.CALL_PHONE);
        if (Build.VERSION.SDK_INT >= 26 && checkSelfPermission(Manifest.permission.ANSWER_PHONE_CALLS) != PackageManager.PERMISSION_GRANTED)
            perms.add(Manifest.permission.ANSWER_PHONE_CALLS);
        if (Build.VERSION.SDK_INT >= 31 && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED)
            perms.add(Manifest.permission.BLUETOOTH_CONNECT);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            perms.add(Manifest.permission.POST_NOTIFICATIONS);
        if (!perms.isEmpty()) requestPermissions(perms.toArray(new String[0]), REQ_PERMS);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_PERMS) {
            refreshLiveInfoPanel();
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                    && continuousMic && !halted && !isSpeaking) {
                handler.postDelayed(this::startVoiceInput, 450);
            }
        }
    }

    private void initFemaleTts() {
        tts = new TextToSpeech(this, status -> {
            if (status == TextToSpeech.SUCCESS) {
                ttsReady = true;
                tts.setLanguage(new Locale("en", "IN"));
                tts.setPitch(1.02f);
                tts.setSpeechRate(0.96f);
                if (Build.VERSION.SDK_INT >= 21 && tts.getVoices() != null) {
                    Voice best = null;
                    for (Voice v : tts.getVoices()) {
                        String n = v.getName().toLowerCase(Locale.ROOT);
                        if (v.getLocale().getLanguage().equals("en") && !v.isNetworkConnectionRequired() &&
                                (n.contains("female") || n.contains("sfg") || n.contains("iol") || n.contains("iom") || n.contains("in-x") || n.contains("en-in-x-enc"))) {
                            best = v;
                            if (v.getQuality() >= Voice.QUALITY_HIGH) break;
                        }
                    }
                    if (best != null) tts.setVoice(best);
                }
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                    @Override public void onStart(String utteranceId) { isSpeaking = true; }
                    @Override public void onDone(String utteranceId) { onSpeechFinished(); }
                    @Override public void onError(String utteranceId) { onSpeechFinished(); }
                });
                if (halted) {
                    runOnUiThread(() -> {
                        statusPill.setText("  •  SHUT DOWN");
                        captionView.setText("PREET is Shut Down. Tap ⚙ Settings → ▶ Start PREET.");
                    });
                } else {
                    SharedPreferences p = getSharedPreferences(PREFS, MODE_PRIVATE);
                    String owner = p.getString("owner_first_name", "Himanshu");
                    int hr = java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY);
                    String part = hr < 12 ? "Good morning" : (hr < 17 ? "Good afternoon" : "Good evening");
                    speak(part + ", " + owner + "! Always right here for you.");
                }
            }
        });
    }

    private void onSpeechFinished() {
        handler.removeCallbacks(ttsTimeoutRunnable);
        handler.post(() -> {
            isSpeaking = false;
            lastSpeechEndedAt = System.currentTimeMillis();
            if (!halted && readerActive && !readerPaused) {
                readerIndex += 1;
                if (readerIndex < readerChunks.size()) {
                    speakForce(readerChunks.get(readerIndex));
                    return;
                }
                readerActive = false;
                readerPaused = false;
            }
            if (!halted) {
                visualState = "idle";
                statusPill.setText("  •  READY");
                if (continuousMic) {
                    handler.postDelayed(this::startVoiceInput, 700);
                }
            }
        });
    }

    private boolean isEchoOrNoise(String raw) {
        String clean = raw == null ? "" : raw.toLowerCase(Locale.ROOT).trim();
        if (clean.isEmpty() || clean.equals("uh") || clean.equals("um") || clean.equals("hmm") || clean.equals("ah")) {
            return true;
        }
        long sinceSpeech = System.currentTimeMillis() - lastSpeechEndedAt;
        if (sinceSpeech < 1200 && !lastSpokenText.isEmpty()) {
            if (lastSpokenText.contains(clean) && clean.length() >= 8) {
                return true;
            }
        }
        return false;
    }

    private void initContinuousSpeechRecognizer() {
        if (!SpeechRecognizer.isRecognitionAvailable(this)) return;
        if (speechRecognizer != null) {
            try { speechRecognizer.destroy(); } catch (Exception ignored) {}
            speechRecognizer = null;
        }
        speechRecognizer = SpeechRecognizer.createSpeechRecognizer(this);
        speechRecognizer.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle params) {
                isListening = true;
                visualState = "listening";
                statusPill.setText("  •  LISTENING...");
            }
            @Override public void onBeginningOfSpeech() {}
            @Override public void onRmsChanged(float rmsdB) {}
            @Override public void onBufferReceived(byte[] buffer) {}
            @Override public void onEndOfSpeech() {
                isListening = false;
                visualState = "thinking";
                statusPill.setText("  •  THINKING...");
            }
            @Override public void onError(int error) {
                isListening = false;
                visualState = "idle";
                statusPill.setText(halted ? "  •  SHUT DOWN" : "  •  READY");
                if (error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY || error == SpeechRecognizer.ERROR_CLIENT || error == SpeechRecognizer.ERROR_AUDIO) {
                    initContinuousSpeechRecognizer();
                }
                if (continuousMic && !halted && !isSpeaking && error != SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                    int delay = (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT) ? 350 : 900;
                    handler.postDelayed(() -> startVoiceInput(), delay);
                }
            }
            @Override public void onResults(Bundle results) {
                isListening = false;
                ArrayList<String> matches = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                if (matches != null && !matches.isEmpty() && !isEchoOrNoise(matches.get(0))) {
                    handleCommand(matches.get(0));
                } else {
                    if (continuousMic && !halted && !isSpeaking) {
                        handler.postDelayed(() -> startVoiceInput(), 420);
                    }
                }
            }
            @Override public void onPartialResults(Bundle partialResults) {
                ArrayList<String> partial = partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                if (partial != null && !partial.isEmpty()) {
                    captionView.setText("You: " + partial.get(0));
                }
            }
            @Override public void onEvent(int eventType, Bundle params) {}
        });
    }

    private void speak(String text) {
        if (halted) return;
        speakForce(text);
    }

    private void speakForce(String text) {
        handler.removeCallbacks(ttsTimeoutRunnable);
        lastSpokenText = text == null ? "" : text.toLowerCase(Locale.ROOT);
        isSpeaking = true;
        visualState = "speaking";
        stopListeningSync();
        runOnUiThread(() -> {
            statusPill.setText("  •  SPEAKING");
            captionView.setText("SONAM: " + text);
        });
        long safeTimeout = Math.max(2000L, Math.min(9000L, (text == null ? 0 : text.length()) * 85L));
        handler.postDelayed(ttsTimeoutRunnable, safeTimeout);
        if (tts != null && ttsReady) {
            Bundle params = new Bundle();
            params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, 1.0f);
            int rc = tts.speak(text, TextToSpeech.QUEUE_FLUSH, params, "preet_msg_" + System.currentTimeMillis());
            if (rc == TextToSpeech.ERROR) {
                handler.postDelayed(this::onSpeechFinished, 1200);
            }
        } else {
            handler.postDelayed(this::onSpeechFinished, 1400);
        }
    }

    private void stopListeningSync() {
        if (isListening && speechRecognizer != null) {
            try { speechRecognizer.stopListening(); } catch (Exception ignored) {}
            isListening = false;
        }
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private GradientDrawable roundBox(int fillArgb, int strokeArgb, int radiusDp, int strokeDp) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fillArgb);
        gd.setCornerRadius(dp(radiusDp));
        if (strokeDp > 0) gd.setStroke(dp(strokeDp), strokeArgb);
        return gd;
    }

    private boolean isNotifAccessEnabled() {
        String flat = Settings.Secure.getString(getContentResolver(), "enabled_notification_listeners");
        return flat != null && flat.contains(getPackageName());
    }

    private void updateLinkChipUi(boolean online) {
        runOnUiThread(() -> {
            if (linkChip == null) return;
            String hostLabel = getSharedPreferences(PREFS, MODE_PRIVATE).getString("core_host_name", "PREET");
            if (online) {
                linkChip.setVisibility(View.VISIBLE);
                linkChip.setText("● " + hostLabel + " Connected");
                linkChip.setTextColor(Color.rgb(74, 222, 128));
                linkChip.setBackground(roundBox(Color.argb(180, 10, 38, 32), Color.argb(170, 74, 222, 128), 99, 1));
            } else {
                linkChip.setVisibility(View.VISIBLE);
                linkChip.setText("○ No Devices");
                linkChip.setTextColor(Color.rgb(251, 191, 36));
                linkChip.setBackground(roundBox(Color.argb(180, 36, 26, 10), Color.argb(150, 251, 191, 36), 99, 1));
            }
        });
    }

    private void buildCleanCharacterUi() {
        FrameLayout root = new FrameLayout(this);
        int screenH = getResources().getDisplayMetrics().heightPixels;

        ScrollView mainScroll = new ScrollView(this);
        mainScroll.setFillViewport(true);
        mainScroll.setBackgroundColor(Color.rgb(4, 12, 34));

        LinearLayout scrollContent = new LinearLayout(this);
        scrollContent.setOrientation(LinearLayout.VERTICAL);

        // Page 1 (Hero): Glassmorphic Animated SONAM Character + Top Link HUD + Voice Command Bar
        FrameLayout heroFrame = new FrameLayout(this);
        heroFrame.setLayoutParams(new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, screenH));

        stageView = new CharacterStageView(this);
        heroFrame.addView(stageView);

        LinearLayout topBar = new LinearLayout(this);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setPadding(dp(14), dp(42), dp(14), dp(8));
        topBar.setGravity(Gravity.CENTER_VERTICAL);

        TextView brand = new TextView(this);
        brand.setText("SONAM 2.0");
        brand.setTextColor(Color.rgb(92, 225, 255));
        brand.setTypeface(null, Typeface.BOLD);
        brand.setTextSize(14f);
        topBar.addView(brand);

        statusPill = new TextView(this);
        statusPill.setText(halted ? " • SHUT DOWN" : " • READY");
        statusPill.setTextColor(Color.rgb(220, 242, 255));
        statusPill.setTextSize(11.5f);
        statusPill.setLayoutParams(new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        topBar.addView(statusPill);

        linkChip = new TextView(this);
        linkChip.setText("○ No Devices");
        linkChip.setTextColor(Color.rgb(251, 191, 36));
        linkChip.setTextSize(11f);
        linkChip.setTypeface(null, Typeface.BOLD);
        linkChip.setPadding(dp(10), dp(6), dp(10), dp(6));
        linkChip.setBackground(roundBox(Color.argb(180, 36, 26, 10), Color.argb(150, 251, 191, 36), 99, 1));
        linkChip.setOnClickListener(v -> settingsPanel.setVisibility(View.VISIBLE));
        topBar.addView(linkChip);

        TextView gearBtn = new TextView(this);
        gearBtn.setText(" ⚙ ");
        gearBtn.setTextColor(Color.WHITE);
        gearBtn.setBackground(roundBox(Color.argb(215, 14, 34, 78), Color.argb(140, 56, 226, 255), 99, 1));
        gearBtn.setTextSize(14f);
        gearBtn.setPadding(dp(11), dp(6), dp(11), dp(6));
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        glp.leftMargin = dp(8);
        gearBtn.setLayoutParams(glp);
        gearBtn.setOnClickListener(v -> settingsPanel.setVisibility(View.VISIBLE));
        topBar.addView(gearBtn);

        heroFrame.addView(topBar, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP));

        // Bottom caption + Glassmorphic Command Dock
        LinearLayout bottomWrap = new LinearLayout(this);
        bottomWrap.setOrientation(LinearLayout.VERTICAL);
        bottomWrap.setPadding(dp(14), dp(8), dp(14), dp(18));

        captionView = new TextView(this);
        captionView.setText("SONAM: Ready, Sir.");
        captionView.setTextColor(Color.rgb(238, 248, 255));
        captionView.setTextSize(13.5f);
        captionView.setGravity(Gravity.CENTER);
        captionView.setPadding(dp(12), dp(6), dp(12), dp(8));
        captionView.setBackground(roundBox(Color.argb(165, 6, 17, 42), Color.argb(95, 56, 226, 255), 14, 1));
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        clp.bottomMargin = dp(10);
        captionView.setLayoutParams(clp);
        bottomWrap.addView(captionView);

        LinearLayout inputRow = new LinearLayout(this);
        inputRow.setOrientation(LinearLayout.HORIZONTAL);
        inputRow.setGravity(Gravity.CENTER_VERTICAL);
        inputRow.setPadding(dp(8), dp(6), dp(8), dp(6));
        inputRow.setBackground(roundBox(Color.argb(225, 6, 18, 46), Color.argb(150, 56, 226, 255), 99, 1));

        TextView micPill = new TextView(this);
        micPill.setText("🎙️");
        micPill.setTextSize(16f);
        micPill.setPadding(dp(10), dp(7), dp(10), dp(7));
        micPill.setBackground(roundBox(Color.argb(190, 14, 42, 88), Color.argb(190, 56, 226, 255), 99, 1));
        micPill.setOnClickListener(v -> {
            if (halted) return;
            handler.removeCallbacks(ttsTimeoutRunnable);
            if (tts != null && isSpeaking) {
                try { tts.stop(); } catch (Exception ignored) {}
                isSpeaking = false;
            }
            startVoiceInput(true);
        });
        inputRow.addView(micPill);

        targetPill = new TextView(this);
        targetPill.setText("Auto");
        targetPill.setTextColor(Color.rgb(126, 226, 255));
        targetPill.setTextSize(11.5f);
        targetPill.setTypeface(null, Typeface.BOLD);
        targetPill.setPadding(dp(10), dp(7), dp(10), dp(7));
        targetPill.setBackground(roundBox(Color.argb(180, 16, 30, 70), Color.argb(140, 167, 139, 250), 99, 1));
        LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        tlp.leftMargin = dp(6);
        targetPill.setLayoutParams(tlp);
        targetPill.setOnClickListener(v -> {
            if ("auto".equals(targetOverride)) {
                targetOverride = "preet";
                targetPill.setText("PREET");
                targetPill.setTextColor(Color.rgb(74, 222, 128));
            } else if ("preet".equals(targetOverride)) {
                targetOverride = "sonam";
                targetPill.setText("SONAM");
                targetPill.setTextColor(Color.rgb(196, 181, 253));
            } else {
                targetOverride = "auto";
                targetPill.setText("Auto");
                targetPill.setTextColor(Color.rgb(126, 226, 255));
            }
        });
        inputRow.addView(targetPill);

        textCommandInput = new EditText(this);
        textCommandInput.setHint("Ask SONAM or PREET...");
        textCommandInput.setHintTextColor(Color.rgb(155, 195, 232));
        textCommandInput.setTextColor(Color.WHITE);
        textCommandInput.setBackgroundColor(Color.TRANSPARENT);
        textCommandInput.setPadding(dp(10), dp(8), dp(6), dp(8));
        textCommandInput.setTextSize(13.5f);
        textCommandInput.setSingleLine(true);
        textCommandInput.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEND);
        textCommandInput.setOnEditorActionListener((tv, actionId, ev) -> {
            String cmd = textCommandInput.getText().toString().trim();
            if (!cmd.isEmpty()) {
                textCommandInput.setText("");
                handleCommand(cmd);
            }
            return true;
        });
        inputRow.addView(textCommandInput, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        TextView sendBtn = new TextView(this);
        sendBtn.setText("➤");
        sendBtn.setTextColor(Color.rgb(3, 16, 36));
        sendBtn.setTypeface(null, Typeface.BOLD);
        sendBtn.setTextSize(14f);
        sendBtn.setPadding(dp(12), dp(7), dp(12), dp(7));
        sendBtn.setBackground(roundBox(Color.rgb(56, 226, 255), Color.rgb(56, 226, 255), 99, 0));
        sendBtn.setOnClickListener(v -> {
            String cmd = textCommandInput.getText().toString().trim();
            if (!cmd.isEmpty()) {
                textCommandInput.setText("");
                handleCommand(cmd);
            }
        });
        inputRow.addView(sendBtn);
        bottomWrap.addView(inputRow);

        TextView scrollHint = new TextView(this);
        scrollHint.setText("↓ Scroll down for Device Health, Permissions & GitHub");
        scrollHint.setTextColor(Color.rgb(164, 200, 232));
        scrollHint.setTextSize(11.5f);
        scrollHint.setGravity(Gravity.CENTER);
        scrollHint.setPadding(0, dp(8), 0, 0);
        bottomWrap.addView(scrollHint);

        heroFrame.addView(bottomWrap, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM));

        scrollContent.addView(heroFrame);

        // Page 2 (Visible ONLY when user scrolls down): User Info + Device & Security Info + Made by Himanshu Sharma
        LinearLayout infoDrawer = new LinearLayout(this);
        infoDrawer.setOrientation(LinearLayout.VERTICAL);
        infoDrawer.setBackgroundColor(Color.rgb(7, 17, 42));
        infoDrawer.setPadding(42, 42, 42, 72);

        TextView infoHeading = new TextView(this);
        infoHeading.setText("👤 USER & DEVICE DETAILS (ZERO IP EXPOSURE)");
        infoHeading.setTextColor(Color.rgb(92, 225, 255));
        infoHeading.setTextSize(13.5f);
        infoHeading.setPadding(0, 0, 0, 16);
        infoDrawer.addView(infoHeading);

        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        EditText ownerNameEt = new EditText(this);
        ownerNameEt.setHint("Your First Name");
        ownerNameEt.setHintTextColor(Color.rgb(150, 185, 220));
        ownerNameEt.setTextColor(Color.WHITE);
        ownerNameEt.setBackgroundColor(Color.argb(180, 15, 34, 74));
        ownerNameEt.setPadding(20, 14, 20, 14);
        ownerNameEt.setText(prefs.getString("owner_first_name", "Himanshu"));
        infoDrawer.addView(ownerNameEt);

        TextView saveNameBtn = new TextView(this);
        saveNameBtn.setText("✓ Save Owner Name");
        saveNameBtn.setTextColor(Color.rgb(74, 222, 128));
        saveNameBtn.setPadding(0, 12, 0, 22);
        saveNameBtn.setOnClickListener(v -> {
            String nm = ownerNameEt.getText().toString().trim().split("\\s+")[0];
            if (!nm.isEmpty()) {
                prefs.edit().putString("owner_first_name", nm).apply();
                refreshLiveInfoPanel();
                speak("Saved your name as " + nm + ", Sir.");
            }
        });
        infoDrawer.addView(saveNameBtn);

        liveInfoDetailsView = new TextView(this);
        liveInfoDetailsView.setTextColor(Color.rgb(220, 238, 255));
        liveInfoDetailsView.setTextSize(13f);
        liveInfoDetailsView.setLineSpacing(6f, 1.15f);
        liveInfoDetailsView.setBackgroundColor(Color.argb(170, 12, 28, 64));
        liveInfoDetailsView.setPadding(24, 22, 24, 22);
        infoDrawer.addView(liveInfoDetailsView);

        TextView madeBy = new TextView(this);
        madeBy.setText("\nMade by Himanshu Sharma (HJ)");
        madeBy.setTextColor(Color.rgb(220, 238, 255));
        madeBy.setTextSize(12.5f);
        madeBy.setGravity(Gravity.CENTER);
        madeBy.setPadding(0, 20, 0, 8);
        infoDrawer.addView(madeBy);

        LinearLayout linkRow = new LinearLayout(this);
        linkRow.setOrientation(LinearLayout.HORIZONTAL);
        linkRow.setGravity(Gravity.CENTER);
        linkRow.setPadding(0, 4, 0, 20);

        TextView profileLink = new TextView(this);
        profileLink.setText("GitHub Profile ↗");
        profileLink.setTextColor(Color.rgb(92, 225, 255));
        profileLink.setBackgroundColor(Color.argb(180, 14, 30, 62));
        profileLink.setTextSize(12.5f);
        profileLink.setPadding(24, 12, 24, 12);
        profileLink.setOnClickListener(v -> startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/HimanshuJangid555"))));
        linkRow.addView(profileLink);

        TextView spacerLink = new TextView(this);
        spacerLink.setText("   ");
        linkRow.addView(spacerLink);

        TextView repoLink = new TextView(this);
        repoLink.setText("HJ · PREET Repository ↗");
        repoLink.setTextColor(Color.rgb(165, 243, 252));
        repoLink.setBackgroundColor(Color.argb(180, 14, 30, 62));
        repoLink.setTextSize(12.5f);
        repoLink.setPadding(24, 12, 24, 12);
        repoLink.setOnClickListener(v -> startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/HimanshuJangid555/PREET-2.0"))));
        linkRow.addView(repoLink);

        infoDrawer.addView(linkRow);

        scrollContent.addView(infoDrawer);
        mainScroll.addView(scrollContent);
        root.addView(mainScroll);

        // Settings Screen with <- Back arrow
        settingsPanel = buildSettingsOverlay();
        settingsPanel.setVisibility(View.GONE);
        root.addView(settingsPanel, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        setContentView(root);
        refreshLiveInfoPanel();
    }

    private void refreshLiveInfoPanel() {
        if (liveInfoDetailsView == null) return;
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String ownerName = prefs.getString("owner_first_name", "Himanshu");
        BatteryManager bm = (BatteryManager) getSystemService(BATTERY_SERVICE);
        int bat = bm != null ? bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) : -1;
        long freeGb = 0;
        try {
            StatFs sf = new StatFs(Environment.getDataDirectory().getPath());
            freeGb = sf.getAvailableBytes() / (1024L * 1024L * 1024L);
        } catch (Exception ignored) {}
        boolean micOk = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        boolean camOk = checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
        boolean phoneOk = checkSelfPermission(Manifest.permission.READ_PHONE_STATE) == PackageManager.PERMISSION_GRANTED;
        boolean notifOk = isNotifAccessEnabled();
        boolean accOk = PreetAccessibilityService.instance != null;
        String linkedUrl = prefs.getString("core_url", "").trim();
        String summary = "Owner: " + ownerName
                + "\nDevice: " + Build.MANUFACTURER + " " + Build.MODEL
                + "\nOS: Android " + Build.VERSION.RELEASE
                + "\nBattery: " + bat + "%  |  Free Storage: " + freeGb + " GB"
                + "\nPREET Core Link: " + (linkedUrl.isEmpty() ? "Searching Wi-Fi..." : "Configured")
                + "\n\nVerified Permissions:"
                + "\n• Microphone: " + (micOk ? "✓ GRANTED" : "⚠ NEEDED")
                + "\n• Camera: " + (camOk ? "✓ GRANTED" : "⚠ NEEDED")
                + "\n• Phone Calls (Ring/Answer): " + (phoneOk ? "✓ GRANTED" : "⚠ NEEDED")
                + "\n• Call & Message Sync (Notif): " + (notifOk ? "✓ ACTIVE" : "⚠ ENABLE IN SETTINGS")
                + "\n• Gesture & Lock Accessibility: " + (accOk ? "✓ ACTIVE" : "⚠ ENABLE IN SETTINGS");
        liveInfoDetailsView.setText(summary);
    }

    private LinearLayout buildSettingsOverlay() {
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackgroundColor(Color.rgb(6, 11, 24));
        panel.setPadding(42, 112, 42, 42);

        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(0, 0, 0, 28);

        TextView backBtn = new TextView(this);
        backBtn.setText("← Back");
        backBtn.setTextColor(Color.WHITE);
        backBtn.setBackgroundColor(Color.argb(180, 14, 30, 62));
        backBtn.setTextSize(15f);
        backBtn.setPadding(26, 14, 26, 14);
        backBtn.setOnClickListener(v -> panel.setVisibility(View.GONE));
        header.addView(backBtn);

        TextView title = new TextView(this);
        title.setText("SONAM 2.0 Settings");
        title.setTextColor(Color.WHITE);
        title.setTextSize(17f);
        header.addView(title);
        panel.addView(header);

        ScrollView scroll = new ScrollView(this);
        LinearLayout list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);

        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);

        Switch micSw = new Switch(this);
        micSw.setText("Always-On Continuous Mic");
        micSw.setTextColor(Color.WHITE);
        micSw.setChecked(continuousMic);
        micSw.setPadding(0, 18, 0, 18);
        micSw.setOnCheckedChangeListener((b, checked) -> {
            continuousMic = checked;
            prefs.edit().putBoolean("continuous_mic", checked).apply();
            if (checked && !halted && !isSpeaking) startVoiceInput();
        });
        list.addView(micSw);

        Switch charSw = new Switch(this);
        charSw.setText("Show PREET Character on Screen");
        charSw.setTextColor(Color.WHITE);
        charSw.setChecked(characterVisible);
        charSw.setPadding(0, 18, 0, 18);
        charSw.setOnCheckedChangeListener((b, checked) -> {
            characterVisible = checked;
            prefs.edit().putBoolean("character_visible", checked).apply();
        });
        list.addView(charSw);

        TextView coreLbl = new TextView(this);
        coreLbl.setText("🔗 Link & Pair With PREET Desktop");
        coreLbl.setTextColor(Color.rgb(92, 225, 255));
        coreLbl.setTypeface(null, Typeface.BOLD);
        coreLbl.setTextSize(14f);
        coreLbl.setPadding(0, dp(12), 0, dp(6));
        list.addView(coreLbl);

        EditText coreUrlEt = new EditText(this);
        coreUrlEt.setHint("PREET Core URL (e.g. http://192.168.1.5:8765)");
        coreUrlEt.setHintTextColor(Color.rgb(130, 165, 205));
        coreUrlEt.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        coreUrlEt.setTextColor(Color.WHITE);
        coreUrlEt.setPadding(dp(12), dp(10), dp(12), dp(10));
        coreUrlEt.setBackground(roundBox(Color.argb(200, 10, 26, 62), Color.argb(120, 56, 226, 255), 12, 1));
        coreUrlEt.setText(prefs.getString("core_url", ""));
        list.addView(coreUrlEt);

        TextView discoverBtn = new TextView(this);
        discoverBtn.setText("🔍 Auto-Discover PREET on Wi-Fi / Hotspot");
        discoverBtn.setTextColor(Color.rgb(3, 16, 36));
        discoverBtn.setTypeface(null, Typeface.BOLD);
        discoverBtn.setGravity(Gravity.CENTER);
        discoverBtn.setPadding(dp(14), dp(11), dp(14), dp(11));
        discoverBtn.setBackground(roundBox(Color.rgb(56, 226, 255), Color.rgb(56, 226, 255), 12, 0));
        LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        dlp.topMargin = dp(8);
        discoverBtn.setLayoutParams(dlp);
        discoverBtn.setOnClickListener(v -> discoverPreetCoreOnLan(coreUrlEt));
        list.addView(discoverBtn);

        EditText pairCodeEt = new EditText(this);
        pairCodeEt.setHint("Enter 6-Digit Random Code from PREET");
        pairCodeEt.setHintTextColor(Color.rgb(130, 165, 205));
        pairCodeEt.setInputType(InputType.TYPE_CLASS_NUMBER);
        pairCodeEt.setTextColor(Color.WHITE);
        pairCodeEt.setPadding(dp(12), dp(10), dp(12), dp(10));
        pairCodeEt.setBackground(roundBox(Color.argb(200, 10, 26, 62), Color.argb(130, 167, 139, 250), 12, 1));
        LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        plp.topMargin = dp(8);
        pairCodeEt.setLayoutParams(plp);
        list.addView(pairCodeEt);

        TextView pairVerifyBtn = new TextView(this);
        pairVerifyBtn.setText("🔗 Verify Random Code & Pair Device");
        pairVerifyBtn.setTextColor(Color.rgb(74, 222, 128));
        pairVerifyBtn.setTypeface(null, Typeface.BOLD);
        pairVerifyBtn.setGravity(Gravity.CENTER);
        pairVerifyBtn.setPadding(dp(14), dp(11), dp(14), dp(11));
        pairVerifyBtn.setBackground(roundBox(Color.argb(190, 10, 38, 32), Color.argb(170, 74, 222, 128), 12, 1));
        LinearLayout.LayoutParams vlp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        vlp.topMargin = dp(8);
        vlp.bottomMargin = dp(12);
        pairVerifyBtn.setLayoutParams(vlp);
        pairVerifyBtn.setOnClickListener(v -> verifyPairingWithCore(coreUrlEt.getText().toString().trim(), pairCodeEt.getText().toString().trim()));
        list.addView(pairVerifyBtn);

        TextView unlinkBtn = new TextView(this);
        unlinkBtn.setText("🔌 Disconnect / Reset Link");
        unlinkBtn.setTextColor(Color.rgb(253, 164, 175));
        unlinkBtn.setTypeface(null, Typeface.BOLD);
        unlinkBtn.setGravity(Gravity.CENTER);
        unlinkBtn.setPadding(dp(14), dp(9), dp(14), dp(9));
        unlinkBtn.setBackground(roundBox(Color.argb(140, 48, 12, 24), Color.argb(140, 244, 63, 94), 12, 1));
        LinearLayout.LayoutParams ulp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        ulp.bottomMargin = dp(10);
        unlinkBtn.setLayoutParams(ulp);
        unlinkBtn.setOnClickListener(v -> {
            prefs.edit().remove("core_url").remove("core_host_name").putBoolean("paired_verified", false).apply();
            coreUrlEt.setText("");
            updateLinkChipUi(false);
            speak("Disconnected, Sir.");
        });
        list.addView(unlinkBtn);

        TextView notifBtn = new TextView(this);
        notifBtn.setText((isNotifAccessEnabled() ? "✓ Call & Message Sync: ON" : "⚠ Enable Call & Message Sync (Notification Access)"));
        notifBtn.setTextColor(isNotifAccessEnabled() ? Color.rgb(74, 222, 128) : Color.rgb(251, 191, 36));
        notifBtn.setPadding(0, dp(10), 0, dp(10));
        notifBtn.setOnClickListener(v -> startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
        list.addView(notifBtn);

        TextView btBtn = new TextView(this);
        btBtn.setText("📶 Open Bluetooth Settings (Pair PC for Range Lock & HFP)");
        btBtn.setTextColor(Color.rgb(140, 228, 255));
        btBtn.setPadding(0, dp(8), 0, dp(10));
        btBtn.setOnClickListener(v -> startActivity(new Intent(Settings.ACTION_BLUETOOTH_SETTINGS)));
        list.addView(btBtn);

        TextView accBtn = new TextView(this);
        accBtn.setText("🛡 Enable Accessibility (Needed for Slide/Swipe & Lock Phone)");
        accBtn.setTextColor(Color.rgb(140, 228, 255));
        accBtn.setPadding(0, 18, 0, 12);
        accBtn.setOnClickListener(v -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        list.addView(accBtn);

        TextView appInfoBtn = new TextView(this);
        appInfoBtn.setText("🔓 App Info (Allow Restricted Settings & Permissions)");
        appInfoBtn.setTextColor(Color.rgb(165, 243, 252));
        appInfoBtn.setPadding(0, 10, 0, 18);
        appInfoBtn.setOnClickListener(v -> {
            Intent i = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()));
            startActivity(i);
        });
        list.addView(appInfoBtn);

        TextView wpBtn = new TextView(this);
        wpBtn.setText("✨ Set Animated Live Wallpaper");
        wpBtn.setTextColor(Color.rgb(140, 228, 255));
        wpBtn.setPadding(0, 18, 0, 18);
        wpBtn.setOnClickListener(v -> openLiveWallpaperChooser());
        list.addView(wpBtn);

        TextView powerBtn = new TextView(this);
        powerBtn.setText(halted ? "▶ Start PREET" : "⏻ Shut Down PREET");
        powerBtn.setTextColor(halted ? Color.rgb(134, 239, 172) : Color.rgb(254, 205, 211));
        powerBtn.setTextSize(15f);
        powerBtn.setPadding(0, 26, 0, 22);
        powerBtn.setOnClickListener(v -> togglePowerState(powerBtn));
        list.addView(powerBtn);

        TextView creatorHdr = new TextView(this);
        creatorHdr.setText("Made by Himanshu Sharma (HJ)");
        creatorHdr.setTextColor(Color.rgb(220, 238, 255));
        creatorHdr.setTextSize(13f);
        creatorHdr.setPadding(0, 20, 0, 8);
        list.addView(creatorHdr);

        TextView profileLink = new TextView(this);
        profileLink.setText("🔗 GitHub Profile (HimanshuJangid555) ↗");
        profileLink.setTextColor(Color.rgb(92, 225, 255));
        profileLink.setTextSize(13f);
        profileLink.setPadding(0, 8, 0, 8);
        profileLink.setOnClickListener(v -> startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/HimanshuJangid555"))));
        list.addView(profileLink);

        TextView creatorLink = new TextView(this);
        creatorLink.setText("🔗 HJ · PREET 2.0 Repository ↗");
        creatorLink.setTextColor(Color.rgb(92, 225, 255));
        creatorLink.setTextSize(13f);
        creatorLink.setPadding(0, 8, 0, 24);
        creatorLink.setOnClickListener(v -> startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/HimanshuJangid555/PREET-2.0"))));
        list.addView(creatorLink);

        scroll.addView(list);
        panel.addView(scroll);
        return panel;
    }

    private void togglePowerState(TextView btn) {
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        if (!halted) {
            halted = true;
            prefs.edit().putBoolean("manual_shutdown", true).apply();
            stopListeningSync();
            btn.setText("▶ Start PREET");
            btn.setTextColor(Color.rgb(134, 239, 172));
            statusPill.setText("  •  SHUT DOWN");
            speakForce("Shutting down now, Sir. Open PREET and tap Start in Settings whenever you need me.");
            handler.postDelayed(() -> finish(), 2600);
        } else {
            halted = false;
            prefs.edit().putBoolean("manual_shutdown", false).apply();
            btn.setText("⏻ Shut Down PREET");
            btn.setTextColor(Color.rgb(254, 205, 211));
            settingsPanel.setVisibility(View.GONE);
            speak("PREET started, Sir. I am ready.");
        }
    }

    private int extractCount(String text, int defVal, int cap) {
        Map<String, String> words = new HashMap<>();
        words.put("once", "1"); words.put("twice", "2"); words.put("thrice", "3");
        words.put("one", "1"); words.put("two", "2"); words.put("three", "3");
        words.put("four", "4"); words.put("five", "5"); words.put("six", "6");
        words.put("seven", "7"); words.put("eight", "8"); words.put("nine", "9"); words.put("ten", "10");
        StringBuilder sb = new StringBuilder();
        for (String tok : text.split("\\s+")) {
            sb.append(words.getOrDefault(tok, tok)).append(' ');
        }
        String noUnits = sb.toString().replaceAll("\\b\\d+\\s*(?:s|sec|secs|second|seconds|min|mins|minute|minutes|%|percent)\\b", "");
        Matcher m = Pattern.compile("\\b(\\d{1,2})\\b").matcher(noUnits);
        if (m.find()) {
            int v = Integer.parseInt(m.group(1));
            return Math.max(1, Math.min(cap, v));
        }
        return defVal;
    }

    private int extractSeconds(String text, int defVal) {
        Matcher m = Pattern.compile("\\b(\\d{1,3})\\s*(?:s|sec|secs|second|seconds)\\b").matcher(text);
        if (m.find()) return Math.max(1, Math.min(300, Integer.parseInt(m.group(1))));
        return defVal;
    }

    private void handleCommand(String raw) {
        handleCommandInternal(raw, false);
    }

    private void handleCommandInternal(String raw, boolean fromRemote) {
        if (halted) return;
        String lowRaw = raw == null ? "" : raw.toLowerCase(Locale.ROOT).trim();
        String low = lowRaw
                .replaceAll("^(?:please|can you|could you|hey\\s+sonam|ok\\s+sonam|okay\\s+sonam|sonam|hey\\s+preet|preet|just)[\\s,.:;-]+", "")
                .replace("shlide", "slide").replace("swpie", "swipe")
                .replace("clik", "click").replace("previos", "previous")
                .replace("forwrd", "forward").replace("bakward", "backward")
                .trim();
        if (low.isEmpty()) {
            if (!fromRemote && continuousMic) handler.postDelayed(this::startVoiceInput, 350);
            return;
        }
        lastActivityAt = System.currentTimeMillis();

        // Explicit Remote Routing to PREET Desktop ("Sonam, lock preet", "volume up on preet", or Target Pill = PREET)
        if (!fromRemote && ("preet".equals(targetOverride) || (!"sonam".equals(targetOverride) && low.matches(".*\\b(preet|preetx|laptop|mac|macbook|pc|desktop|computer|windows)\\b.*")))) {
            SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
            String coreUrl = prefs.getString("core_url", "").trim();
            if (coreUrl.isEmpty()) {
                speak("Sir, Preet is not connected.");
            } else {
                forwardToCore(coreUrl, raw, "preet");
            }
            return;
        }

        // Explicit Phone Call Control (TelecomManager API 28+)
        if (low.contains("pick my call") || low.contains("answer call") || low.contains("accept call") || low.contains("call.accept")) {
            boolean ok = PreetCallAndNotifService.acceptRingingCall(this);
            speak(ok ? "Call accepted, Sir." : "Sir, please grant Answer Phone Calls permission to accept calls.");
            return;
        }
        if (low.contains("decline call") || low.contains("reject call") || low.contains("cut call") || low.contains("call.reject")) {
            boolean ok = PreetCallAndNotifService.rejectCall(this);
            speak(ok ? "Call declined, Sir." : "Sir, please grant Answer Phone Calls permission to decline calls.");
            return;
        }
        if (low.contains("ring phone") || low.contains("ring sonam") || low.equals("ring") || low.contains("find phone") || low.contains("find sonam")) {
            ringPhoneNow();
            pushPhoneAlert("HJ · SONAM Ring", "Finding your phone, Sir!");
            return;
        }

        int count = extractCount(low, 1, 20);
        int secs = extractSeconds(low, 0);

        if (low.contains("shut down") || low.contains("shutdown") || low.contains("turn off sonam")
                || low.contains("quit sonam") || low.equals("quit")) {
            SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
            halted = true;
            prefs.edit().putBoolean("manual_shutdown", true).apply();
            stopListeningSync();
            statusPill.setText("  •  SHUT DOWN");
            speakForce("Shutting down now, Sir. Open PREET and tap Start in Settings whenever you need me.");
            handler.postDelayed(() -> finish(), 2600);
            return;
        }

        if (low.equals("stop") || low.equals("preet stop") || low.contains("stop reading") || low.equals("pause reading")) {
            if (readerActive) {
                readerPaused = true;
                if (tts != null) tts.stop();
                isSpeaking = false;
                speakForce("Stopped reading, Sir. Say continue or restart whenever you want.");
                return;
            }
        } else if (low.equals("continue") || low.equals("resume") || low.contains("continue reading") || low.contains("resume reading")) {
            if (!readerChunks.isEmpty() && readerIndex < readerChunks.size()) {
                readerActive = true;
                readerPaused = false;
                speakForce(readerChunks.get(readerIndex));
                return;
            }
            speak("Nothing paused to continue reading, Sir.");
            return;
        } else if (low.equals("restart") || low.contains("restart reading") || low.contains("read from start")) {
            if (!readerChunks.isEmpty()) {
                readerIndex = 0;
                readerActive = true;
                readerPaused = false;
                speakForce(readerChunks.get(0));
                return;
            }
        } else if (low.contains("read this") || low.contains("speak this") || low.contains("read aloud") || low.equals("read")) {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            String txt = "";
            if (cm != null && cm.hasPrimaryClip()) {
                ClipData cd = cm.getPrimaryClip();
                if (cd != null && cd.getItemCount() > 0 && cd.getItemAt(0).getText() != null) {
                    txt = cd.getItemAt(0).getText().toString().trim();
                }
            }
            if (txt.isEmpty()) {
                speak("Copy any text or open a page via Core to read aloud, Sir.");
                return;
            }
            readerChunks.clear();
            for (String s : txt.split("(?<=[.!?])\\s+")) {
                if (!s.trim().isEmpty()) readerChunks.add(s.trim());
            }
            if (readerChunks.isEmpty()) readerChunks.add(txt);
            readerIndex = 0;
            readerActive = true;
            readerPaused = false;
            speakForce(readerChunks.get(0));
            return;
        }

        // Numbered selection ("open 2", "play second") from recent search results
        Matcher numSelM = Pattern.compile("^(?:open|play|select|choose)?\\s*(?:youtube|google|number|no|result)?\\s*(first|1st|second|2nd|third|3rd|fourth|4th|\\d{1,2})$").matcher(low);
        if (numSelM.find() && !lastSearchItems.isEmpty()) {
            String tok = numSelM.group(1);
            int idx = tok.startsWith("1") || tok.equals("first") ? 1 : (tok.startsWith("2") || tok.equals("second") ? 2 : (tok.startsWith("3") || tok.equals("third") ? 3 : (tok.startsWith("4") || tok.equals("fourth") ? 4 : Integer.parseInt(tok))));
            if (idx >= 1 && idx <= lastSearchItems.size()) {
                String[] chosen = lastSearchItems.get(idx - 1);
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(chosen[1])));
                speak("Opening option " + idx + ": " + chosen[0] + ", Sir.");
                return;
            }
        }

        // Sticky follow-up ("more", "again", "up", "down", "3 times") without repeating scroll/volume/brightness
        if (!activeAxis.isEmpty() && (low.equals("more") || low.equals("again") || low.equals("up") || low.equals("down")
                || low.equals("left") || low.equals("right") || low.matches("^(\\d{1,2}|more|again|up|down|left|right|times|time|\\s)+$"))) {
            String d = (low.contains("up") || low.contains("increase")) ? "up"
                    : ((low.contains("down") || low.contains("decrease")) ? "down"
                    : (low.contains("left") ? "left" : (low.contains("right") ? "right" : activeAxisDir)));
            activeAxisDir = d;
            if (activeAxis.equals("scroll") || activeAxis.equals("swipe")) {
                PreetAccessibilityService acc = PreetAccessibilityService.instance;
                if (acc != null && acc.performSwipeSequence(d, count)) {
                    speak("Done " + d + " " + count + " times, Sir.");
                } else {
                    speak("Please enable PREET Accessibility service first, Sir.");
                }
                return;
            } else if (activeAxis.equals("volume")) {
                handleVolumeCommand("volume " + d, count);
                return;
            } else if (activeAxis.equals("brightness")) {
                handleBrightnessCommand(d, count, -1);
                return;
            }
        }

        if ((low.contains("light") || low.contains("torch") || low.contains("flash")) && (low.contains("off") || low.contains("stop") || low.contains("close"))) {
            toggleTorch(false);
        } else if (low.contains("light") || low.contains("torch") || low.contains("flash")) {
            toggleTorch(true);
        } else if (low.contains("wifi")) {
            if (Build.VERSION.SDK_INT >= 29) {
                startActivity(new Intent(Settings.Panel.ACTION_WIFI));
            } else {
                startActivity(new Intent(Settings.ACTION_WIFI_SETTINGS));
            }
            speak("Opened Wi-Fi controls, Sir.");
        } else if (low.contains("bluetooth") || low.startsWith("connect ")) {
            startActivity(new Intent(Settings.ACTION_BLUETOOTH_SETTINGS));
            speak("Opened Bluetooth settings, Sir.");
        } else if (low.contains("hotspot")) {
            startActivity(new Intent(Settings.ACTION_WIRELESS_SETTINGS));
            speak("Opened Hotspot and Network settings, Sir.");
        } else if (low.contains("brightness")) {
            String d = (low.contains("down") || low.contains("dim") || low.contains("low")) ? "down" : "up";
            activeAxis = "brightness"; activeAxisDir = d;
            Matcher lm = Pattern.compile("\\b(\\d{1,3})\\b").matcher(low);
            int pct = lm.find() ? Integer.parseInt(lm.group(1)) : (low.contains("max") || low.contains("full") ? 100 : -1);
            handleBrightnessCommand(d, count, pct);
        } else if (low.contains("notification") && (low.contains("clear") || low.contains("clean") || low.contains("remove"))) {
            PreetCallAndNotifService nSvc = PreetCallAndNotifService.instance;
            if (nSvc != null && nSvc.clearAllNotifications()) {
                speak("Cleared your notifications, Sir.");
            } else {
                startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));
                speak("Sir, please enable PREET Notification Access to clear notifications.");
            }
        } else if (low.contains("remind") && secs > 0) {
            String taskTxt = raw.replaceAll("(?i)^.*?\\b(to|for|about)\\b", "").trim();
            final String finalMsg = taskTxt.isEmpty() ? "Time is up!" : taskTxt;
            speak("I'll remind you in " + secs + " seconds, Sir.");
            handler.postDelayed(() -> pushPhoneAlert("PREET Reminder", finalMsg), secs * 1000L);
        } else if (low.contains("lock") && !low.contains("unlock")) {
            PreetAccessibilityService acc = PreetAccessibilityService.instance;
            if (acc != null && acc.lockPhone()) {
                speak("Phone locked, Sir.");
            } else {
                speak("Sir, please enable PREET Accessibility permission to lock the phone.");
                startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
            }
        } else if (low.contains("slide") || low.contains("swipe") || low.contains("scroll")) {
            String dir = low.contains("right") ? "right" : (low.contains("up") ? "up" : (low.contains("down") ? "down" : "left"));
            activeAxis = low.contains("scroll") ? "scroll" : "swipe";
            activeAxisDir = dir;
            PreetAccessibilityService acc = PreetAccessibilityService.instance;
            if (acc != null && acc.performSwipeSequence(dir, count)) {
                speak((low.contains("scroll") ? "Scrolled " : "Slid ") + dir + " " + count + " times, Sir.");
            } else {
                speak("Sir, please enable PREET Accessibility service so I can slide or scroll.");
                startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
            }
        } else if (low.contains("wallpaper")) {
            openLiveWallpaperChooser();
            speak("Opening Live Wallpaper settings, Sir.");
        } else if (low.contains("photo") || low.contains("pic") || low.contains("picture") || low.contains("selfie")) {
            capturePhotos(Math.min(count, 10), secs);
        } else if (low.contains("camera")) {
            openCamera();
        } else if (low.contains("play") || low.contains("pause")) {
            dispatchMediaKey(KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE, 1);
        } else if (low.contains("next")) {
            dispatchMediaKey(KeyEvent.KEYCODE_MEDIA_NEXT, count);
        } else if (low.contains("previous") || low.contains("prev")) {
            dispatchMediaKey(KeyEvent.KEYCODE_MEDIA_PREVIOUS, count);
        } else if (low.contains("forward")) {
            dispatchMediaKey(KeyEvent.KEYCODE_DPAD_RIGHT, Math.max(1, Math.min(12, Math.round(secs / 5f))));
        } else if (low.contains("backward") || low.contains("rewind")) {
            dispatchMediaKey(KeyEvent.KEYCODE_DPAD_LEFT, Math.max(1, Math.min(12, Math.round(secs / 5f))));
        } else if (low.contains("volume") || low.contains("sound") || low.contains("mute")) {
            activeAxis = "volume";
            activeAxisDir = low.contains("down") ? "down" : "up";
            handleVolumeCommand(low, count);
        } else if ((low.contains("search") || low.contains("find")) && (low.contains("youtube") || low.contains("google") || low.contains("chrome") || low.length() > 8)) {
            String q = low.replaceAll("\\b(preet|hey|open|launch|chrome|youtube|google|search|find|on|for|and|play)\\b", "").trim();
            boolean yt = low.contains("youtube") || low.contains("play");
            if (!q.isEmpty()) {
                try {
                    String enc = URLEncoder.encode(q, "UTF-8");
                    String u1 = yt ? ("https://www.youtube.com/results?search_query=" + enc) : ("https://www.google.com/search?q=" + enc);
                    lastSearchItems.clear();
                    lastSearchItems.add(new String[]{q + " (Top Search)", u1});
                    lastSearchItems.add(new String[]{q + " (Tutorial / Video)", "https://www.youtube.com/results?search_query=" + URLEncoder.encode(q + " tutorial", "UTF-8")});
                    lastSearchItems.add(new String[]{q + " (Google Overview)", "https://www.google.com/search?q=" + enc});
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(u1)));
                    speak("1. " + lastSearchItems.get(0)[0] + " | 2. " + lastSearchItems.get(1)[0] + " | 3. " + lastSearchItems.get(2)[0] + ". Say open 1, 2 or 3, Sir.");
                } catch (Exception e) {
                    speak("Sir, I couldn't open search.");
                }
            } else {
                speak("Sir, sorry I don't understand.");
            }
        } else if (low.startsWith("type ") || low.startsWith("write ") || low.startsWith("send message ") || low.startsWith("message ")) {
            String txt = raw.replaceFirst("(?i)^(?:hey\\s+preet|preet)?\\s*(?:send\\s+message|message|type|write)\\s*", "").trim();
            android.content.ClipboardManager cm = (android.content.ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (cm != null && !txt.isEmpty()) {
                cm.setPrimaryClip(android.content.ClipData.newPlainText("PREET", txt));
                speak("Ready to paste in any chat or app: " + txt);
            } else {
                speak("What would you like me to write, Sir?");
            }
        } else if (low.startsWith("open ") || low.startsWith("launch ")) {
            openAndroidApp(low.replaceFirst("^(open|launch)\\s+", "").trim());
        } else if (low.contains("alarm") || low.contains("wake me")) {
            java.util.regex.Matcher am = java.util.regex.Pattern.compile("(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm)?").matcher(low);
            int hr = 7, min = 0;
            if (am.find()) {
                hr = Integer.parseInt(am.group(1));
                min = am.group(2) != null ? Integer.parseInt(am.group(2)) : 0;
                String mer = am.group(3) != null ? am.group(3) : "";
                if ("pm".equals(mer) && hr < 12) hr += 12;
                if ("am".equals(mer) && hr == 12) hr = 0;
            }
            try {
                Intent alarmIntent = new Intent(android.provider.AlarmClock.ACTION_SET_ALARM)
                    .putExtra(android.provider.AlarmClock.EXTRA_HOUR, Math.max(0, Math.min(23, hr)))
                    .putExtra(android.provider.AlarmClock.EXTRA_MINUTES, Math.max(0, Math.min(59, min)))
                    .putExtra(android.provider.AlarmClock.EXTRA_MESSAGE, "PREET Alarm")
                    .putExtra(android.provider.AlarmClock.EXTRA_SKIP_UI, true);
                startActivity(alarmIntent);
                speak("Alarm set for " + String.format(Locale.US, "%02d:%02d", hr, min) + ", Sir.");
            } catch (Exception e) {
                SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
                String prev = prefs.getString("pending_work_list", "");
                prefs.edit().putString("pending_work_list", "• Alarm: " + raw + "\n" + prev).apply();
                speak("Saved alarm locally: " + String.format(Locale.US, "%02d:%02d", hr, min) + ", Sir.");
            }
        } else if (low.contains("remind") || low.contains("reminder")) {
            if (low.contains("my work") || low.contains("show reminder") || low.contains("pending")) {
                SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
                String list = prefs.getString("pending_work_list", "").trim();
                speak(list.isEmpty() ? "Sir, all your work and reminders are complete!" : "Pending work, Sir: " + list.replace("\n", "; "));
            } else {
                SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
                String prev = prefs.getString("pending_work_list", "");
                prefs.edit().putString("pending_work_list", "• " + raw + "\n" + prev).apply();
                speak("Reminder saved, Sir: " + raw + ". I'll keep remembering it until you mark it done.");
            }
        } else if (low.contains("complete work") || low.contains("finished my work") || low.contains("work done") || low.contains("done reminder")) {
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString("pending_work_list", "").apply();
            speak("Great job, Sir! Marked your pending work complete.");
        } else if (low.contains("take a note") || low.contains("take note") || low.contains("add task") || low.contains("daily task")) {
            String note = raw.replaceFirst("(?i)^.*?\\b(?:note|task)\\b\\s*[:-]*", "").trim();
            if (!note.isEmpty()) {
                SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
                String prev = prefs.getString("notes_list", "");
                prefs.edit().putString("notes_list", "• " + note + "\n" + prev).apply();
                speak("Saved, Sir: " + note);
            } else {
                speak("Sir, what note should I save?");
            }
        } else if (low.contains("show note") || low.contains("my note") || low.contains("my task")) {
            String notes = getSharedPreferences(PREFS, MODE_PRIVATE).getString("notes_list", "").trim();
            speak(notes.isEmpty() ? "Sir, you have no saved notes yet." : "Your notes, Sir: " + notes.replace("\n", "; "));
        } else if (low.contains("battery") || low.contains("status")) {
            reportStatus();
        } else if (low.contains("time") || low.contains("baje") || low.contains("clock")) {
            speak("Sir, it's " + new SimpleDateFormat("h:mm a", Locale.US).format(new Date()) + " right now.");
        } else if (low.contains("date") || low.contains("what day") || low.contains("which day") || low.contains("day today") || low.equals("today")) {
            speak("Today is " + new SimpleDateFormat("EEEE, MMMM d, yyyy", Locale.US).format(new Date()) + ", Sir.");
        } else if (low.contains("bye") || low.contains("goodbye") || low.contains("see you") || low.contains("take care")) {
            speak("Goodbye, Sir! Take care — I'll be right here whenever you need me.");
        } else if (low.contains("how are you") || low.contains("whats up") || low.contains("what's up")) {
            speak("I'm feeling lovely and ready for your commands, Sir!");
        } else if (low.contains("can you hear") || low.contains("are you there")) {
            speak("Yes Sir, I can hear you clearly! Tell me what you need.");
        } else if (low.contains("tired") || low.contains("sad")) {
            speak("Take a little rest, Sir. I'm right here with you.");
        } else if (low.contains("thank")) {
            speak("Anytime, Sir! Always happy to help.");
        } else if (low.contains("silent mode") || low.equals("silent") || low.contains("put phone on silent")) {
            setPhoneRingerMode(AudioManager.RINGER_MODE_SILENT);
            return;
        } else if (low.contains("vibrate mode") || low.contains("vibration mode") || low.equals("vibrate")) {
            setPhoneRingerMode(AudioManager.RINGER_MODE_VIBRATE);
            return;
        } else if (low.contains("ring mode") || low.contains("normal mode") || low.contains("sound on")) {
            setPhoneRingerMode(AudioManager.RINGER_MODE_NORMAL);
            return;
        } else if (low.startsWith("call ") || low.startsWith("dial ")) {
            String target = low.replaceFirst("^(?:call|dial)\\s+", "").trim();
            dialPhoneNumber(target);
            return;
        } else if (low.contains("who created") || low.contains("creator") || low.contains("who made") || low.contains("himanshu sharma") || low.contains("who built") || low.contains("who are you") || low.contains("your name")) {
            speak("Himanshu Sharma created me, Sir.");
        } else if (low.contains("joke")) {
            speak("Why do programmers prefer dark mode? Because light attracts bugs!");
        } else if (low.contains("morning")) {
            String owner = getSharedPreferences(PREFS, MODE_PRIVATE).getString("owner_first_name", "Himanshu");
            speak("Good morning, " + owner + "! Wishing you a great day ahead.");
        } else if (low.contains("afternoon")) {
            String owner = getSharedPreferences(PREFS, MODE_PRIVATE).getString("owner_first_name", "Himanshu");
            speak("Good afternoon, " + owner + "! Hope your day is going smoothly.");
        } else if (low.contains("evening")) {
            String owner = getSharedPreferences(PREFS, MODE_PRIVATE).getString("owner_first_name", "Himanshu");
            speak("Good evening, " + owner + "! How can I help tonight?");
        } else if (low.contains("good night") || low.equals("night")) {
            String owner = getSharedPreferences(PREFS, MODE_PRIVATE).getString("owner_first_name", "Himanshu");
            speak("Good night, " + owner + "! Rest well, Sir.");
        } else if (low.contains("hello") || low.equals("hi") || low.equals("hey") || low.equals("ok") || low.equals("okay") || low.equals("fine")) {
            String owner = getSharedPreferences(PREFS, MODE_PRIVATE).getString("owner_first_name", "Himanshu");
            int hr = java.util.Calendar.getInstance().get(java.util.Calendar.HOUR_OF_DAY);
            String part = hr < 12 ? "Good morning" : (hr < 17 ? "Good afternoon" : "Good evening");
            speak(part + ", " + owner + "! Always right here whenever you need me.");
        } else {
            if ("preet".equals(targetOverride)) {
                SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
                String coreUrl = prefs.getString("core_url", "");
                if (!coreUrl.isEmpty()) {
                    forwardToCore(coreUrl, raw, "preet");
                    return;
                }
            }
            speak("Sir, sorry I don't understand.");
        }
    }

    private void handleBrightnessCommand(String dir, int count, int pct) {
        if (!Settings.System.canWrite(this)) {
            Intent i = new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + getPackageName()));
            startActivity(i);
            speak("Sir, please allow Modify System Settings so I can adjust screen brightness.");
            return;
        }
        try {
            int cur = Settings.System.getInt(getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, 128);
            int next = pct >= 0 ? Math.max(10, Math.min(255, Math.round(pct * 2.55f)))
                    : (dir.equals("down") ? Math.max(10, cur - count * 35) : Math.min(255, cur + count * 35));
            Settings.System.putInt(getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL);
            Settings.System.putInt(getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, next);
            speak("Screen brightness updated, Sir.");
        } catch (Exception e) {
            speak("Couldn't update brightness, Sir.");
        }
    }

    private void handleVolumeCommand(String low, int count) {
        AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
        if (am == null) { speak("Audio unavailable, Sir."); return; }
        if (low.contains("mute") && !low.contains("unmute")) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, 0);
            speak("Audio muted, Sir.");
        } else if (low.contains("unmute")) {
            am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_UNMUTE, 0);
            speak("Audio unmuted, Sir.");
        } else if (low.contains("down") || low.contains("decrease") || low.contains("low")) {
            for (int i = 0; i < count; i++) am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI);
            speak("Volume decreased, Sir.");
        } else {
            for (int i = 0; i < count; i++) am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI);
            speak("Volume increased, Sir.");
        }
    }

    private void openAndroidApp(String name) {
        Map<String, String> pkgMap = new HashMap<>();
        pkgMap.put("chrome", "com.android.chrome");
        pkgMap.put("youtube", "com.google.android.youtube");
        pkgMap.put("whatsapp", "com.whatsapp");
        pkgMap.put("instagram", "com.instagram.android");
        pkgMap.put("gmail", "com.google.android.gm");
        pkgMap.put("maps", "com.google.android.apps.maps");
        if (name.contains("settings")) {
            startActivity(new Intent(Settings.ACTION_SETTINGS));
            speak("Opened Settings, Sir.");
            return;
        }
        String pkg = pkgMap.get(name.toLowerCase(Locale.ROOT));
        if (pkg != null) {
            Intent launch = getPackageManager().getLaunchIntentForPackage(pkg);
            if (launch != null) {
                startActivity(launch);
                speak("Opened " + name + ", Sir.");
                return;
            }
        }
        speak("Sir, I couldn't find app " + name + ".");
    }

    private void toggleTorch(boolean on) {
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            speak("Sir, you haven't given me Camera permission to do that.");
            requestMinimalPermissions();
            return;
        }
        try {
            CameraManager cm = (CameraManager) getSystemService(Context.CAMERA_SERVICE);
            for (String id : cm.getCameraIdList()) {
                Boolean hasFlash = cm.getCameraCharacteristics(id).get(CameraCharacteristics.FLASH_INFO_AVAILABLE);
                if (Boolean.TRUE.equals(hasFlash)) {
                    cm.setTorchMode(id, on);
                    torchOn = on;
                    speak(on ? "Torch turned on, Sir." : "Torch turned off, Sir.");
                    return;
                }
            }
            speak("Sir, I can't find a flash unit.");
        } catch (Exception e) {
            speak("Sir, I can't control the torch.");
        }
    }

    private void openCamera() {
        Intent intent = new Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA);
        if (intent.resolveActivity(getPackageManager()) != null) {
            startActivity(intent);
            speak("Opening camera, Sir.");
        } else {
            speak("Sir, I can't open the camera.");
        }
    }

    private void capturePhotos(int count, int delaySec) {
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            speak("Sir, you haven't given me Camera permission to do that.");
            requestMinimalPermissions();
            return;
        }
        speak((count > 1 ? "Preparing to capture " + count + " photos" : "Capturing photo") + (delaySec > 0 ? " in " + delaySec + " seconds, Sir." : ", Sir."));
        handler.postDelayed(() -> {
            Intent intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            if (intent.resolveActivity(getPackageManager()) != null) {
                startActivity(intent);
            } else {
                speak("Sir, I can't capture a photo.");
            }
        }, Math.max(0, delaySec) * 1000L);
    }

    private void dispatchMediaKey(int keyCode, int count) {
        AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
        if (am != null) {
            int n = Math.max(1, Math.min(20, count));
            for (int i = 0; i < n; i++) {
                final int delay = i * 120;
                handler.postDelayed(() -> {
                    long now = SystemClock.uptimeMillis();
                    am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN, keyCode, 0));
                    am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_UP, keyCode, 0));
                }, delay);
            }
            speak(n > 1 ? "Done " + n + " times, Sir." : "Done, Sir.");
        }
    }

    private void reportStatus() {
        BatteryManager bm = (BatteryManager) getSystemService(BATTERY_SERVICE);
        int pct = bm != null ? bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) : -1;
        speak("Sir, battery is at " + pct + " percent.");
    }

    private void openLiveWallpaperChooser() {
        try {
            Intent intent = new Intent(WallpaperManager.ACTION_CHANGE_LIVE_WALLPAPER);
            intent.putExtra(WallpaperManager.EXTRA_LIVE_WALLPAPER_COMPONENT,
                    new ComponentName(this, PreetWallpaperService.class));
            startActivity(intent);
        } catch (Exception e) {
            startActivity(new Intent(WallpaperManager.ACTION_LIVE_WALLPAPER_CHOOSER));
        }
    }

    private void startVoiceInput() {
        startVoiceInput(false);
    }

    private void startVoiceInput(boolean manualTap) {
        if (halted || (isSpeaking && !manualTap)) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            speak("Sir, you haven't given me Microphone permission to do that.");
            requestMinimalPermissions();
            return;
        }
        if (speechRecognizer != null) {
            if (isListening) {
                if (!manualTap) return;
                stopListeningSync();
            }
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US");
            intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
            intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3);
            try {
                speechRecognizer.startListening(intent);
                return;
            } catch (Exception ignored) {
                isListening = false;
                initContinuousSpeechRecognizer();
            }
        }
        if (!manualTap) return;
        // Fallback dialog when user taps mic and background SpeechRecognizer is unavailable
        visualState = "listening";
        statusPill.setText("  •  LISTENING...");
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US");
        intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak command to SONAM...");
        try {
            startActivityForResult(intent, REQ_VOICE);
        } catch (Exception e) {
            speak("Sir, voice recognition is unavailable on this device.");
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_VOICE && resultCode == RESULT_OK && data != null) {
            ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (matches != null && !matches.isEmpty()) {
                handleCommand(matches.get(0));
            }
        } else {
            visualState = "idle";
            statusPill.setText("  •  READY");
        }
    }

    private void ringPhoneNow() {
        try {
            android.os.Vibrator vib = (android.os.Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (vib != null) {
                if (Build.VERSION.SDK_INT >= 26) {
                    vib.vibrate(android.os.VibrationEffect.createOneShot(1800, android.os.VibrationEffect.DEFAULT_AMPLITUDE));
                } else {
                    vib.vibrate(1800);
                }
            }
            Uri ringUri = android.media.RingtoneManager.getDefaultUri(android.media.RingtoneManager.TYPE_RINGTONE);
            android.media.Ringtone r = android.media.RingtoneManager.getRingtone(getApplicationContext(), ringUri);
            if (r != null) {
                r.play();
                handler.postDelayed(() -> {
                    try { if (r.isPlaying()) r.stop(); } catch (Exception ignored) {}
                }, 4000);
            }
        } catch (Exception ignored) {}
    }

    private void discoverPreetCoreOnLan(EditText targetEt) {
        final boolean quiet = (targetEt == null);
        if (!discoveringLan.compareAndSet(false, true)) return;
        if (!quiet) speak("Searching for PREET on your Wi-Fi network, Sir.");
        new Thread(() -> {
            try {
                String localIp = getLocalWifiIp();
                // 1) Try UDP broadcast (global + directed subnet)
                try (DatagramSocket sock = new DatagramSocket()) {
                    sock.setBroadcast(true);
                    sock.setSoTimeout(1600);
                    byte[] req = "PREET_DISCOVER_V2".getBytes("UTF-8");
                    sock.send(new DatagramPacket(req, req.length, InetAddress.getByName("255.255.255.255"), 8767));
                    if (localIp.contains(".") && !"127.0.0.1".equals(localIp)) {
                        String prefix = localIp.substring(0, localIp.lastIndexOf('.') + 1);
                        try {
                            sock.send(new DatagramPacket(req, req.length, InetAddress.getByName(prefix + "255"), 8767));
                        } catch (Exception ignored) {}
                    }
                    byte[] buf = new byte[1024];
                    DatagramPacket pkt = new DatagramPacket(buf, buf.length);
                    sock.receive(pkt);
                    JSONObject obj = new JSONObject(new String(pkt.getData(), 0, pkt.getLength(), "UTF-8"));
                    String foundUrl = obj.optString("core_url", "");
                    if (!foundUrl.isEmpty()) {
                        String hostName = obj.optString("host", "PREET");
                        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                            .putString("core_url", foundUrl)
                            .putString("core_host_name", hostName)
                            .apply();
                        runOnUiThread(() -> {
                            if (targetEt != null) targetEt.setText(foundUrl);
                            refreshLiveInfoPanel();
                        });
                        if (!quiet) speak("Found " + hostName + ". Enter the 6-digit random code to pair, Sir.");
                        return;
                    }
                } catch (Exception ignored) {}

                // 2) Fallback: Fast 8-thread /24 HTTP /api/v1/health scan when UDP broadcast is filtered
                if (localIp.contains(".") && !"127.0.0.1".equals(localIp)) {
                    String prefix = localIp.substring(0, localIp.lastIndexOf('.') + 1);
                    final java.util.concurrent.atomic.AtomicReference<String> discovered = new java.util.concurrent.atomic.AtomicReference<>("");
                    java.util.concurrent.ExecutorService pool = java.util.concurrent.Executors.newFixedThreadPool(8);
                    java.util.concurrent.CountDownLatch latch = new java.util.concurrent.CountDownLatch(254);
                    for (int host = 1; host <= 254; host++) {
                        final String candidate = "http://" + prefix + host + ":8765";
                        pool.submit(() -> {
                            try {
                                if (!discovered.get().isEmpty()) return;
                                HttpURLConnection conn = (HttpURLConnection) new URL(candidate + "/api/v1/health").openConnection();
                                conn.setConnectTimeout(260);
                                conn.setReadTimeout(260);
                                if (conn.getResponseCode() == 200) {
                                    BufferedReader hbr = new BufferedReader(new InputStreamReader(conn.getInputStream()));
                                    StringBuilder hsb = new StringBuilder();
                                    String hl;
                                    while ((hl = hbr.readLine()) != null) hsb.append(hl);
                                    JSONObject ho = new JSONObject(hsb.toString());
                                    if ("PREET".equalsIgnoreCase(ho.optString("product", ""))) {
                                        discovered.compareAndSet("", candidate);
                                    }
                                }
                            } catch (Exception ignored) {
                            } finally {
                                latch.countDown();
                            }
                        });
                    }
                    try { latch.await(4, java.util.concurrent.TimeUnit.SECONDS); } catch (Exception ignored) {}
                    pool.shutdownNow();
                    String found = discovered.get();
                    if (!found.isEmpty()) {
                        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString("core_url", found).apply();
                        runOnUiThread(() -> {
                            if (targetEt != null) targetEt.setText(found);
                            refreshLiveInfoPanel();
                        });
                        if (!quiet) speak("Found PREET on Wi-Fi. Enter the 6-digit random code to pair, Sir.");
                        return;
                    }
                }
                if (!quiet) speak("Could not auto-discover PREET on Wi-Fi. Make sure both devices are on the same Wi-Fi or Hotspot, Sir.");
            } finally {
                discoveringLan.set(false);
            }
        }).start();
    }

    private void verifyPairingWithCore(String baseUrl, String code) {
        if (baseUrl.isEmpty() || code.isEmpty()) {
            speak("Please enter both PREET Core URL and the 6-digit random code, Sir.");
            return;
        }
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString("core_url", baseUrl).apply();
        new Thread(() -> {
            try {
                URL url = new URL(baseUrl.replaceAll("/+$", "") + "/api/v1/pairing/verify");
                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setConnectTimeout(4000);
                conn.setDoOutput(true);
                JSONObject body = new JSONObject();
                body.put("code", code);
                body.put("device_id", "sonam-android");
                body.put("label", "SONAM (" + Build.MODEL + ")");
                body.put("platform", "android");
                body.put("node_role", "sonam");
                body.put("bt_name", Build.MODEL);
                body.put("endpoint_url", "http://" + getLocalWifiIp() + ":8766");
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body.toString().getBytes("UTF-8"));
                }
                int codeHttp = conn.getResponseCode();
                if (codeHttp == 200) {
                    getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean("paired_verified", true).apply();
                    updateLinkChipUi(true);
                    runOnUiThread(() -> settingsPanel.setVisibility(View.GONE));
                    speak("Device verified and paired with PREET, Sir!");
                } else {
                    updateLinkChipUi(false);
                    speak("Invalid or expired pairing code. Generate a fresh code on PREET and try again, Sir.");
                }
            } catch (Exception e) {
                updateLinkChipUi(false);
                speak("Sir, Preet is not reachable at that address.");
            }
        }).start();
    }

    private void forwardToCore(String baseUrl, String cmd, String overrideTarget) {
        new Thread(() -> {
            try {
                URL url = new URL(baseUrl.replaceAll("/+$", "") + "/api/v1/tasks");
                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setDoOutput(true);
                conn.setConnectTimeout(4000);
                JSONObject body = new JSONObject();
                body.put("input", cmd);
                body.put("input_source", "voice");
                if (overrideTarget != null && !overrideTarget.isEmpty()) {
                    body.put("override_target", overrideTarget);
                }
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body.toString().getBytes("UTF-8"));
                }
                BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream()));
                StringBuilder sb = new StringBuilder();
                String line;
                while ((line = br.readLine()) != null) sb.append(line);
                JSONObject resp = new JSONObject(sb.toString());
                speak(resp.optString("speak_text", resp.optString("result_message", resp.optString("message", "Done, Sir."))));
            } catch (Exception e) {
                speak("Sir, Preet is not connected.");
            }
        }).start();
    }

    private String getLocalWifiIp() {
        String fallback = "127.0.0.1";
        try {
            for (NetworkInterface nif : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!nif.isUp() || nif.isLoopback()) continue;
                String name = nif.getName().toLowerCase(Locale.ROOT);
                for (InetAddress addr : Collections.list(nif.getInetAddresses())) {
                    if (!addr.isLoopbackAddress() && addr instanceof Inet4Address) {
                        String ip = addr.getHostAddress();
                        if (name.startsWith("wlan") || name.startsWith("ap") || name.startsWith("eth")) {
                            return ip;
                        }
                        if (!name.startsWith("tun") && !name.startsWith("rmnet") && !name.startsWith("dummy")) {
                            fallback = ip;
                        }
                    }
                }
            }
        } catch (Exception ignored) {}
        return fallback;
    }

    private int hbFailures = 0;

    private void startHeartbeatLoop() {
        handler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (!halted && hbInFlight.compareAndSet(false, true)) {
                    SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
                    String baseUrl = prefs.getString("core_url", "").trim();
                    if (!baseUrl.isEmpty()) {
                        new Thread(() -> {
                            try {
                                BatteryManager bm = (BatteryManager) getSystemService(BATTERY_SERVICE);
                                int bat = bm != null ? bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) : -1;
                                boolean charging = bm != null && bm.isCharging();
                                double freeGb = 0.0;
                                try {
                                    StatFs sf = new StatFs(Environment.getDataDirectory().getPath());
                                    freeGb = Math.round((sf.getAvailableBytes() / (1024.0 * 1024.0 * 1024.0)) * 100.0) / 100.0;
                                } catch (Exception ignored) {}

                                URL url = new URL(baseUrl.replaceAll("/+$", "") + "/api/v1/devices/heartbeat");
                                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                                conn.setRequestMethod("POST");
                                conn.setRequestProperty("Content-Type", "application/json");
                                conn.setDoOutput(true);
                                conn.setConnectTimeout(3000);
                                conn.setReadTimeout(3000);
                                JSONObject hb = new JSONObject();
                                hb.put("node_id", "sonam-android");
                                hb.put("label", Build.MODEL != null && !Build.MODEL.isEmpty() ? Build.MODEL : "Android Phone");
                                hb.put("bt_name", Build.MODEL != null ? Build.MODEL : "Android Phone");
                                hb.put("node_role", "sonam");
                                hb.put("platform", "android");
                                hb.put("battery_pct", bat);
                                hb.put("is_charging", charging);
                                hb.put("storage_free_gb", freeGb);
                                hb.put("rssi_ema", -55.0);
                                hb.put("endpoint_url", "http://" + getLocalWifiIp() + ":8766");
                                try (OutputStream os = conn.getOutputStream()) {
                                    os.write(hb.toString().getBytes("UTF-8"));
                                }
                                int rc = conn.getResponseCode();
                                hbFailures = (rc == 200) ? 0 : hbFailures + 1;
                                updateLinkChipUi(rc == 200);
                            } catch (Exception ignored) {
                                hbFailures++;
                                updateLinkChipUi(false);
                            } finally {
                                hbInFlight.set(false);
                            }
                        }).start();
                    } else {
                        hbInFlight.set(false);
                    }
                }
                handler.postDelayed(this, 6000);
            }
        }, 3000);
    }

    private void startRemoteCommandServer() {
        if (remoteServerRunning) return;
        remoteServerRunning = true;
        new Thread(() -> {
            try {
                remoteServerSocket = new ServerSocket(8766);
                while (remoteServerRunning) {
                    Socket client = remoteServerSocket.accept();
                    new Thread(() -> handleRemoteSocket(client)).start();
                }
            } catch (Exception ignored) {}
        }).start();
    }

    private void handleRemoteSocket(Socket client) {
        try (Socket s = client) {
            InputStream is = s.getInputStream();
            ByteArrayOutputStream hdrBuf = new ByteArrayOutputStream();
            int prev3 = -1, prev2 = -1, prev1 = -1, b;
            while ((b = is.read()) != -1) {
                hdrBuf.write(b);
                if (prev3 == '\r' && prev2 == '\n' && prev1 == '\r' && b == '\n') break;
                if (hdrBuf.size() > 16384) break;
                prev3 = prev2; prev2 = prev1; prev1 = b;
            }
            String headersText = hdrBuf.toString("UTF-8");
            int contentLength = 0;
            for (String hLine : headersText.split("\r\n")) {
                if (hLine.toLowerCase(Locale.ROOT).startsWith("content-length:")) {
                    contentLength = Integer.parseInt(hLine.substring(15).trim());
                }
            }
            byte[] bodyBytes = new byte[Math.max(0, Math.min(32768, contentLength))];
            int read = 0;
            while (read < bodyBytes.length) {
                int r = is.read(bodyBytes, read, bodyBytes.length - read);
                if (r < 0) break;
                read += r;
            }
            JSONObject req = read > 0 ? new JSONObject(new String(bodyBytes, 0, read, "UTF-8")) : new JSONObject();
            String cmd = req.optString("input", "").trim();
            JSONObject resp = new JSONObject();
            resp.put("ok", !cmd.isEmpty());
            resp.put("state", "SUCCEEDED");
            resp.put("result_message", cmd.isEmpty() ? "Empty remote command" : "Executed on SONAM: " + cmd);
            resp.put("speak_text", cmd.isEmpty() ? "Empty remote command" : "Executed on SONAM, Sir.");
            if (!cmd.isEmpty()) {
                runOnUiThread(() -> handleCommandInternal(cmd, true));
            }
            byte[] out = resp.toString().getBytes("UTF-8");
            OutputStream os = s.getOutputStream();
            os.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: " + out.length + "\r\n\r\n").getBytes("UTF-8"));
            os.write(out);
            os.flush();
        } catch (Exception ignored) {}
    }

    private void startAlertPolling() {
        handler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (!halted) {
                    SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
                    String baseUrl = prefs.getString("core_url", "");
                    if (!baseUrl.isEmpty()) {
                        new Thread(() -> {
                            try {
                                URL url = new URL(baseUrl.replaceAll("/+$", "") + "/api/v1/alerts");
                                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                                conn.setConnectTimeout(3000);
                                BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream()));
                                StringBuilder sb = new StringBuilder();
                                String line;
                                while ((line = br.readLine()) != null) sb.append(line);
                                JSONArray arr = new JSONObject(sb.toString()).optJSONArray("alerts");
                                if (arr != null) {
                                    for (int i = 0; i < arr.length(); i++) {
                                        JSONObject a = arr.getJSONObject(i);
                                        String aid = a.optString("alert_id");
                                        if (!a.optBoolean("acknowledged") && !seenAlerts.contains(aid)) {
                                            seenAlerts.add(aid);
                                            pushPhoneAlert(a.optString("title", "PREET Alert"), a.optString("message", ""));
                                        }
                                    }
                                }
                            } catch (Exception ignored) {}
                        }).start();
                    }
                }
                handler.postDelayed(this, 15000);
            }
        }, 5000);
    }

    private void pushPhoneAlert(String title, String message) {
        NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm != null) {
            Notification.Builder b = Build.VERSION.SDK_INT >= 26
                    ? new Notification.Builder(this, CHANNEL_ID)
                    : new Notification.Builder(this);
            b.setSmallIcon(R.drawable.ic_hj)
                    .setContentTitle(title)
                    .setContentText(message)
                    .setAutoCancel(true);
            nm.notify((int) (System.currentTimeMillis() % 100000), b.build());
        }
        speak(title + ". " + message);
    }

    private void setPhoneRingerMode(int mode) {
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (mode == AudioManager.RINGER_MODE_SILENT && Build.VERSION.SDK_INT >= 23 && nm != null && !nm.isNotificationPolicyAccessGranted()) {
                startActivity(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS));
                speak("Sir, please grant Do Not Disturb access for silent mode.");
                return;
            }
            AudioManager am = (AudioManager) getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                am.setRingerMode(mode);
                String label = mode == AudioManager.RINGER_MODE_SILENT ? "silent"
                        : (mode == AudioManager.RINGER_MODE_VIBRATE ? "vibrate" : "ring");
                speak("Phone set to " + label + " mode, Sir.");
            }
        } catch (SecurityException se) {
            startActivity(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS));
            speak("Sir, please allow Do Not Disturb access first.");
        } catch (Exception e) {
            speak("Sir, I couldn't change the ringer mode.");
        }
    }

    private void dialPhoneNumber(String target) {
        if (target == null || target.isEmpty()) {
            speak("Who should I call, Sir?");
            return;
        }
        String digits = target.replaceAll("[^0-9+*#]", "");
        if (digits.length() >= 3) {
            boolean hasCallPerm = checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED;
            Intent intent = new Intent(hasCallPerm ? Intent.ACTION_CALL : Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(digits)));
            startActivity(intent);
            speak((hasCallPerm ? "Calling " : "Dialing ") + digits + ", Sir.");
        } else {
            Intent intent = new Intent(Intent.ACTION_DIAL);
            startActivity(intent);
            speak("Opened Phone dialer for " + target + ", Sir.");
        }
    }
}
