package com.hj.preet;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Locale;

/**
 * Clean, lightweight, scratch-built SONAM 2.0 Android Activity.
 * Modularized into SonamStageView, SonamBrain, and SonamLinkManager for 3GB RAM speed & reliability.
 */
public class MainActivity extends Activity {
    private static final int REQ_VOICE = 1001;
    private static final int REQ_PERMS = 1002;
    private static final String CHANNEL_ID = "hj_preet_alerts";
    private static final String PREFS = "preet_prefs";

    private SonamStageView stageView;
    private SonamBrain brain;
    private SonamLinkManager linkManager;

    private TextView statusPill;
    private TextView linkChip;
    private TextView captionView;
    private TextView targetPill;
    private EditText commandInput;
    private LinearLayout settingsPanel;
    private EditText coreUrlInput;

    private TextToSpeech tts;
    private SpeechRecognizer speechRecognizer;
    private volatile boolean ttsReady = false;
    private boolean continuousMic = true;
    private boolean characterVisible = true;
    private boolean halted = false;
    private boolean isListening = false;
    private boolean isSpeaking = false;
    private String targetOverride = "auto";
    private String lastSpokenText = "";
    private long lastSpeechEndedAt = 0L;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable ttsTimeout = this::onSpeechFinished;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        continuousMic = prefs.getBoolean("continuous_mic", true);
        characterVisible = prefs.getBoolean("character_visible", true);
        halted = prefs.getBoolean("manual_shutdown", false);

        createNotificationChannel();
        brain = new SonamBrain(this, new SonamBrain.Host() {
            @Override public void speak(String text) { speakText(text); }
            @Override public void requestPermissionsIfNeeded() { requestMinimalPermissions(); }
            @Override public void onShutdownRequested() { shutdownApp(); }
            @Override public void forwardToPreet(String rawCmd) { linkManager.forwardTask(rawCmd, "preet"); }
        });
        linkManager = new SonamLinkManager(this, new SonamLinkManager.Listener() {
            @Override public void onLinkStatusChanged(boolean connected, String hostName) { updateLinkChip(connected, hostName); }
            @Override public void onDiscovered(String coreUrl, String hostName) {
                if (coreUrlInput != null) coreUrlInput.setText(coreUrl);
            }
            @Override public void onSpeak(String message) { speakText(message); }
            @Override public void onRemoteCommand(String cmd) { brain.execute(cmd, "sonam", true); }
        });

        buildUi();
        initTts();
        initSpeechRecognizer();
        requestMinimalPermissions();
        linkManager.start();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (stageView != null) stageView.startTicker();
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                && continuousMic && !halted && !isSpeaking && !isListening) {
            handler.postDelayed(() -> startVoiceInput(false), 600);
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
        handler.removeCallbacksAndMessages(null);
        if (linkManager != null) linkManager.stop();
        if (speechRecognizer != null) {
            try { speechRecognizer.destroy(); } catch (Exception ignored) {}
        }
        if (tts != null) {
            try { tts.shutdown(); } catch (Exception ignored) {}
        }
        super.onDestroy();
    }

    private void buildUi() {
        FrameLayout root = new FrameLayout(this);

        stageView = new SonamStageView(this);
        stageView.setVisualState(characterVisible, halted, isListening, isSpeaking);
        root.addView(stageView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        // Top Bar
        LinearLayout topBar = new LinearLayout(this);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setPadding(dp(14), dp(38), dp(14), dp(8));
        topBar.setGravity(Gravity.CENTER_VERTICAL);

        TextView brand = new TextView(this);
        brand.setText("SONAM 2.0");
        brand.setTextColor(Color.rgb(92, 225, 255));
        brand.setTypeface(null, Typeface.BOLD);
        brand.setTextSize(15f);
        topBar.addView(brand);

        statusPill = new TextView(this);
        statusPill.setText(halted ? "  •  SHUT DOWN" : "  •  READY");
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
        gearBtn.setTextSize(14f);
        gearBtn.setPadding(dp(11), dp(6), dp(11), dp(6));
        gearBtn.setBackground(roundBox(Color.argb(215, 14, 34, 78), Color.argb(140, 56, 226, 255), 99, 1));
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        glp.leftMargin = dp(8);
        gearBtn.setLayoutParams(glp);
        gearBtn.setOnClickListener(v -> settingsPanel.setVisibility(View.VISIBLE));
        topBar.addView(gearBtn);

        root.addView(topBar, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP));

        // Bottom Voice & Command Dock
        LinearLayout bottomWrap = new LinearLayout(this);
        bottomWrap.setOrientation(LinearLayout.VERTICAL);
        bottomWrap.setPadding(dp(14), dp(8), dp(14), dp(18));

        captionView = new TextView(this);
        captionView.setText("SONAM: Ready, Sir.");
        captionView.setTextColor(Color.rgb(238, 248, 255));
        captionView.setTextSize(13.5f);
        captionView.setGravity(Gravity.CENTER);
        captionView.setPadding(dp(12), dp(8), dp(12), dp(8));
        captionView.setBackground(roundBox(Color.argb(175, 6, 17, 42), Color.argb(100, 56, 226, 255), 14, 1));
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        clp.bottomMargin = dp(10);
        captionView.setLayoutParams(clp);
        bottomWrap.addView(captionView);

        LinearLayout inputRow = new LinearLayout(this);
        inputRow.setOrientation(LinearLayout.HORIZONTAL);
        inputRow.setGravity(Gravity.CENTER_VERTICAL);
        inputRow.setPadding(dp(8), dp(6), dp(8), dp(6));
        inputRow.setBackground(roundBox(Color.argb(230, 6, 18, 46), Color.argb(160, 56, 226, 255), 99, 1));

        TextView micBtn = new TextView(this);
        micBtn.setText("🎙️");
        micBtn.setTextSize(16f);
        micBtn.setPadding(dp(10), dp(7), dp(10), dp(7));
        micBtn.setBackground(roundBox(Color.argb(200, 14, 42, 88), Color.argb(190, 56, 226, 255), 99, 1));
        micBtn.setOnClickListener(v -> {
            if (halted) return;
            handler.removeCallbacks(ttsTimeout);
            if (tts != null && isSpeaking) {
                try { tts.stop(); } catch (Exception ignored) {}
                isSpeaking = false;
            }
            startVoiceInput(true);
        });
        inputRow.addView(micBtn);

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
        targetPill.setOnClickListener(v -> cycleTargetOverride());
        inputRow.addView(targetPill);

        commandInput = new EditText(this);
        commandInput.setHint("Type or speak...");
        commandInput.setHintTextColor(Color.rgb(155, 195, 232));
        commandInput.setTextColor(Color.WHITE);
        commandInput.setBackgroundColor(Color.TRANSPARENT);
        commandInput.setPadding(dp(10), dp(8), dp(6), dp(8));
        commandInput.setTextSize(13.5f);
        commandInput.setSingleLine(true);
        commandInput.setImeOptions(EditorInfo.IME_ACTION_SEND);
        commandInput.setOnEditorActionListener((tv, actionId, ev) -> {
            submitTypedCommand();
            return true;
        });
        inputRow.addView(commandInput, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));

        TextView sendBtn = new TextView(this);
        sendBtn.setText("➤");
        sendBtn.setTextColor(Color.rgb(3, 16, 36));
        sendBtn.setTypeface(null, Typeface.BOLD);
        sendBtn.setTextSize(14f);
        sendBtn.setPadding(dp(12), dp(7), dp(12), dp(7));
        sendBtn.setBackground(roundBox(Color.rgb(56, 226, 255), Color.rgb(56, 226, 255), 99, 0));
        sendBtn.setOnClickListener(v -> submitTypedCommand());
        inputRow.addView(sendBtn);

        bottomWrap.addView(inputRow);
        root.addView(bottomWrap, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM));

        buildSettingsOverlay(root);
        setContentView(root);
    }

    private void buildSettingsOverlay(FrameLayout root) {
        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        settingsPanel = new LinearLayout(this);
        settingsPanel.setOrientation(LinearLayout.VERTICAL);
        settingsPanel.setBackgroundColor(Color.argb(246, 5, 13, 34));
        settingsPanel.setPadding(dp(18), dp(42), dp(18), dp(24));
        settingsPanel.setVisibility(View.GONE);
        settingsPanel.setClickable(true);

        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(0, 0, 0, dp(14));

        TextView backBtn = new TextView(this);
        backBtn.setText("← Back");
        backBtn.setTextColor(Color.rgb(92, 225, 255));
        backBtn.setTextSize(14f);
        backBtn.setTypeface(null, Typeface.BOLD);
        backBtn.setPadding(0, 0, dp(14), 0);
        backBtn.setOnClickListener(v -> settingsPanel.setVisibility(View.GONE));
        header.addView(backBtn);

        TextView title = new TextView(this);
        title.setText("SONAM 2.0 Settings");
        title.setTextColor(Color.WHITE);
        title.setTextSize(17f);
        title.setTypeface(null, Typeface.BOLD);
        header.addView(title);
        settingsPanel.addView(header);

        ScrollView scroll = new ScrollView(this);
        LinearLayout list = new LinearLayout(this);
        list.setOrientation(LinearLayout.VERTICAL);

        Switch micSw = new Switch(this);
        micSw.setText("Always-On Continuous Voice");
        micSw.setTextColor(Color.WHITE);
        micSw.setChecked(continuousMic);
        micSw.setPadding(0, dp(10), 0, dp(10));
        micSw.setOnCheckedChangeListener((b, chk) -> {
            continuousMic = chk;
            prefs.edit().putBoolean("continuous_mic", chk).apply();
            if (chk && !halted && !isSpeaking) startVoiceInput(false);
        });
        list.addView(micSw);

        Switch charSw = new Switch(this);
        charSw.setText("Show Character on Screen");
        charSw.setTextColor(Color.WHITE);
        charSw.setChecked(characterVisible);
        charSw.setPadding(0, dp(10), 0, dp(10));
        charSw.setOnCheckedChangeListener((b, chk) -> {
            characterVisible = chk;
            prefs.edit().putBoolean("character_visible", chk).apply();
            stageView.setVisualState(characterVisible, halted, isListening, isSpeaking);
        });
        list.addView(charSw);

        TextView wpBtn = makeActionButton("🖼️ Set Animated Live Wallpaper", Color.rgb(3, 16, 36), Color.rgb(167, 139, 250));
        wpBtn.setOnClickListener(v -> {
            settingsPanel.setVisibility(View.GONE);
            brain.openWallpaperChooser();
        });
        list.addView(wpBtn);

        TextView linkHdr = new TextView(this);
        linkHdr.setText("🔗 Link & Pair With Desktop (PREET)");
        linkHdr.setTextColor(Color.rgb(92, 225, 255));
        linkHdr.setTypeface(null, Typeface.BOLD);
        linkHdr.setTextSize(14f);
        linkHdr.setPadding(0, dp(14), 0, dp(6));
        list.addView(linkHdr);

        coreUrlInput = new EditText(this);
        coreUrlInput.setHint("Core URL (e.g. http://192.168.1.5:8765)");
        coreUrlInput.setHintTextColor(Color.rgb(130, 165, 205));
        coreUrlInput.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        coreUrlInput.setTextColor(Color.WHITE);
        coreUrlInput.setPadding(dp(12), dp(10), dp(12), dp(10));
        coreUrlInput.setBackground(roundBox(Color.argb(200, 10, 26, 62), Color.argb(120, 56, 226, 255), 12, 1));
        coreUrlInput.setText(prefs.getString("core_url", ""));
        list.addView(coreUrlInput);

        TextView discoverBtn = makeActionButton("🔍 Auto-Discover Desktop on Wi-Fi", Color.rgb(3, 16, 36), Color.rgb(56, 226, 255));
        discoverBtn.setOnClickListener(v -> linkManager.autoDiscover(false));
        list.addView(discoverBtn);

        EditText codeInput = new EditText(this);
        codeInput.setHint("Enter 6-Digit Random Code");
        codeInput.setHintTextColor(Color.rgb(130, 165, 205));
        codeInput.setInputType(InputType.TYPE_CLASS_NUMBER);
        codeInput.setTextColor(Color.WHITE);
        codeInput.setPadding(dp(12), dp(10), dp(12), dp(10));
        codeInput.setBackground(roundBox(Color.argb(200, 10, 26, 62), Color.argb(130, 167, 139, 250), 12, 1));
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        clp.topMargin = dp(8);
        codeInput.setLayoutParams(clp);
        list.addView(codeInput);

        TextView verifyBtn = makeActionButton("🔗 Verify Code & Connect", Color.rgb(3, 16, 36), Color.rgb(74, 222, 128));
        verifyBtn.setOnClickListener(v -> linkManager.verifyPairing(
                coreUrlInput.getText().toString().trim(),
                codeInput.getText().toString().trim(),
                () -> settingsPanel.setVisibility(View.GONE)
        ));
        list.addView(verifyBtn);

        TextView unlinkBtn = makeActionButton("🔌 Disconnect / Reset Link", Color.rgb(253, 164, 175), Color.argb(160, 48, 12, 24));
        unlinkBtn.setOnClickListener(v -> {
            linkManager.disconnect();
            coreUrlInput.setText("");
            speakText("Disconnected, Sir.");
        });
        list.addView(unlinkBtn);

        TextView notifPerm = makePermLink("🔔 Call & Notification Sync Access", () -> startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)));
        list.addView(notifPerm);
        TextView accPerm = makePermLink("🛡 Accessibility (Gestures & Lock Phone)", () -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        list.addView(accPerm);
        TextView btPerm = makePermLink("📶 Bluetooth Settings", () -> startActivity(new Intent(Settings.ACTION_BLUETOOTH_SETTINGS)));
        list.addView(btPerm);
        TextView dndPerm = makePermLink("🔕 Do Not Disturb (Silent Mode Access)", () -> startActivity(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS)));
        list.addView(dndPerm);

        scroll.addView(list);
        settingsPanel.addView(scroll, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));
        root.addView(settingsPanel);
    }

    private TextView makeActionButton(String label, int fg, int bgCol) {
        TextView tv = new TextView(this);
        tv.setText(label);
        tv.setTextColor(fg);
        tv.setTypeface(null, Typeface.BOLD);
        tv.setGravity(Gravity.CENTER);
        tv.setPadding(dp(14), dp(11), dp(14), dp(11));
        tv.setBackground(roundBox(bgCol, bgCol, 12, 0));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(8);
        tv.setLayoutParams(lp);
        return tv;
    }

    private TextView makePermLink(String label, Runnable action) {
        TextView tv = new TextView(this);
        tv.setText(label);
        tv.setTextColor(Color.rgb(140, 228, 255));
        tv.setPadding(0, dp(10), 0, dp(10));
        tv.setOnClickListener(v -> action.run());
        return tv;
    }

    private void cycleTargetOverride() {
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
    }

    private void submitTypedCommand() {
        String cmd = commandInput.getText().toString().trim();
        if (cmd.isEmpty()) return;
        commandInput.setText("");
        if (halted) {
            halted = false;
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean("manual_shutdown", false).apply();
        }
        brain.execute(cmd, targetOverride, false);
    }

    private void initTts() {
        tts = new TextToSpeech(this, status -> {
            if (status == TextToSpeech.SUCCESS) {
                ttsReady = true;
                tts.setLanguage(new Locale("en", "IN"));
                tts.setPitch(1.02f);
                tts.setSpeechRate(1.0f);
                if (Build.VERSION.SDK_INT >= 21 && tts.getVoices() != null) {
                    for (Voice v : tts.getVoices()) {
                        String n = v.getName().toLowerCase(Locale.ROOT);
                        if (v.getLocale() != null && "en".equalsIgnoreCase(v.getLocale().getLanguage())
                                && (n.contains("female") || n.contains("samantha") || n.contains("karen") || n.contains("en-in-x"))) {
                            tts.setVoice(v);
                            break;
                        }
                    }
                }
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                    @Override public void onStart(String utteranceId) { isSpeaking = true; }
                    @Override public void onDone(String utteranceId) { onSpeechFinished(); }
                    @Override public void onError(String utteranceId) { onSpeechFinished(); }
                });
                if (!halted) {
                    String owner = getSharedPreferences(PREFS, MODE_PRIVATE).getString("owner_first_name", "Himanshu");
                    speakText("Hello " + owner + "! SONAM is ready.");
                }
            }
        });
    }

    private void speakText(String text) {
        if (halted || text == null || text.isEmpty()) return;
        handler.removeCallbacks(ttsTimeout);
        lastSpokenText = text.toLowerCase(Locale.ROOT);
        isSpeaking = true;
        stopListeningSync();
        runOnUiThread(() -> {
            statusPill.setText("  •  SPEAKING");
            captionView.setText("SONAM: " + text);
            stageView.setVisualState(characterVisible, halted, false, true);
        });
        long safeTimeout = Math.max(1800L, Math.min(8000L, text.length() * 80L));
        handler.postDelayed(ttsTimeout, safeTimeout);
        if (tts != null && ttsReady) {
            Bundle params = new Bundle();
            params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, 1.0f);
            int rc = tts.speak(text, TextToSpeech.QUEUE_FLUSH, params, "sonam_" + System.currentTimeMillis());
            if (rc == TextToSpeech.ERROR) {
                handler.postDelayed(this::onSpeechFinished, 900);
            }
        } else {
            handler.postDelayed(this::onSpeechFinished, 1100);
        }
    }

    private void onSpeechFinished() {
        handler.removeCallbacks(ttsTimeout);
        handler.post(() -> {
            isSpeaking = false;
            lastSpeechEndedAt = System.currentTimeMillis();
            statusPill.setText(halted ? "  •  SHUT DOWN" : "  •  READY");
            stageView.setVisualState(characterVisible, halted, isListening, false);
            if (!halted && continuousMic) {
                handler.postDelayed(() -> startVoiceInput(false), 550);
            }
        });
    }

    private void initSpeechRecognizer() {
        if (!SpeechRecognizer.isRecognitionAvailable(this)) return;
        if (speechRecognizer != null) {
            try { speechRecognizer.destroy(); } catch (Exception ignored) {}
            speechRecognizer = null;
        }
        speechRecognizer = SpeechRecognizer.createSpeechRecognizer(this);
        speechRecognizer.setRecognitionListener(new RecognitionListener() {
            @Override public void onReadyForSpeech(Bundle params) {
                isListening = true;
                statusPill.setText("  •  LISTENING...");
                stageView.setVisualState(characterVisible, halted, true, isSpeaking);
            }
            @Override public void onBeginningOfSpeech() {}
            @Override public void onRmsChanged(float rmsdB) {}
            @Override public void onBufferReceived(byte[] buffer) {}
            @Override public void onEndOfSpeech() {
                isListening = false;
                statusPill.setText("  •  THINKING...");
                stageView.setVisualState(characterVisible, halted, false, isSpeaking);
            }
            @Override public void onError(int error) {
                isListening = false;
                statusPill.setText(halted ? "  •  SHUT DOWN" : "  •  READY");
                stageView.setVisualState(characterVisible, halted, false, isSpeaking);
                if (error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY || error == SpeechRecognizer.ERROR_CLIENT || error == SpeechRecognizer.ERROR_AUDIO) {
                    initSpeechRecognizer();
                }
                if (continuousMic && !halted && !isSpeaking && error != SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) {
                    int delay = (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT) ? 400 : 1000;
                    handler.postDelayed(() -> startVoiceInput(false), delay);
                }
            }
            @Override public void onResults(Bundle results) {
                isListening = false;
                ArrayList<String> matches = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                if (matches != null && !matches.isEmpty() && !isEcho(matches.get(0))) {
                    String cmd = matches.get(0);
                    captionView.setText("You: " + cmd);
                    brain.execute(cmd, targetOverride, false);
                } else if (continuousMic && !halted && !isSpeaking) {
                    handler.postDelayed(() -> startVoiceInput(false), 450);
                }
            }
            @Override public void onPartialResults(Bundle partialResults) {
                ArrayList<String> p = partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
                if (p != null && !p.isEmpty()) captionView.setText("You: " + p.get(0));
            }
            @Override public void onEvent(int eventType, Bundle params) {}
        });
    }

    private boolean isEcho(String raw) {
        String clean = raw == null ? "" : raw.toLowerCase(Locale.ROOT).trim();
        if (clean.isEmpty() || clean.equals("uh") || clean.equals("um")) return true;
        return (System.currentTimeMillis() - lastSpeechEndedAt) < 1200 && !lastSpokenText.isEmpty()
                && lastSpokenText.contains(clean) && clean.length() >= 8;
    }

    private void startVoiceInput(boolean manualTap) {
        if (halted || (isSpeaking && !manualTap)) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            if (manualTap) speakText("Please allow Microphone permission, Sir.");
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
                initSpeechRecognizer();
            }
        }
        if (!manualTap) return;
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
        intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US");
        intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "Speak to SONAM...");
        try {
            startActivityForResult(intent, REQ_VOICE);
        } catch (Exception e) {
            speakText("Voice recognition is unavailable on this device, Sir.");
        }
    }

    private void stopListeningSync() {
        if (isListening && speechRecognizer != null) {
            try { speechRecognizer.stopListening(); } catch (Exception ignored) {}
            isListening = false;
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_VOICE && resultCode == RESULT_OK && data != null) {
            ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (matches != null && !matches.isEmpty()) {
                captionView.setText("You: " + matches.get(0));
                brain.execute(matches.get(0), targetOverride, false);
            }
        }
    }

    private void updateLinkChip(boolean connected, String hostName) {
        if (linkChip == null) return;
        if (connected) {
            linkChip.setText("● " + (hostName.isEmpty() ? "PREET" : hostName) + " Connected");
            linkChip.setTextColor(Color.rgb(74, 222, 128));
            linkChip.setBackground(roundBox(Color.argb(180, 10, 38, 32), Color.argb(170, 74, 222, 128), 99, 1));
        } else {
            linkChip.setText("○ No Devices");
            linkChip.setTextColor(Color.rgb(251, 191, 36));
            linkChip.setBackground(roundBox(Color.argb(180, 36, 26, 10), Color.argb(150, 251, 191, 36), 99, 1));
        }
    }

    private void shutdownApp() {
        halted = true;
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean("manual_shutdown", true).apply();
        stopListeningSync();
        speakText("Shutting down now, Sir.");
        handler.postDelayed(this::finish, 2000);
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "SONAM Alerts", NotificationManager.IMPORTANCE_HIGH);
            NotificationManager nm = getSystemService(NotificationManager.class);
            if (nm != null) nm.createNotificationChannel(ch);
        }
    }

    private void requestMinimalPermissions() {
        ArrayList<String> perms = new ArrayList<>();
        String[] wanted = {
                Manifest.permission.RECORD_AUDIO,
                Manifest.permission.CAMERA,
                Manifest.permission.READ_PHONE_STATE,
                Manifest.permission.READ_CALL_LOG,
                Manifest.permission.CALL_PHONE,
                Manifest.permission.ANSWER_PHONE_CALLS
        };
        for (String p : wanted) {
            if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) perms.add(p);
        }
        if (Build.VERSION.SDK_INT >= 31 && checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) != PackageManager.PERMISSION_GRANTED) {
            perms.add(Manifest.permission.BLUETOOTH_CONNECT);
        }
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            perms.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (!perms.isEmpty()) requestPermissions(perms.toArray(new String[0]), REQ_PERMS);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_PERMS && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                && continuousMic && !halted && !isSpeaking) {
            handler.postDelayed(() -> startVoiceInput(false), 450);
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
}
