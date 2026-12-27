package com.hj.preet;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.StatFs;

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
import java.net.URL;
import java.util.Collections;
import java.util.Locale;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Clean, thread-safe LAN + Bluetooth linking manager for SONAM <-> PREET Desktop.
 * Uses a single ScheduledExecutorService for heartbeat and avoids background thread storms.
 */
public class SonamLinkManager {
    public interface Listener {
        void onLinkStatusChanged(boolean connected, String hostName);
        void onDiscovered(String coreUrl, String hostName);
        void onSpeak(String message);
        void onRemoteCommand(String cmd);
    }

    private static final String PREFS = "preet_prefs";
    private final Context ctx;
    private final Listener listener;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final AtomicBoolean discovering = new AtomicBoolean(false);
    private final AtomicBoolean hbInFlight = new AtomicBoolean(false);
    private ScheduledExecutorService scheduler;
    private ServerSocket serverSocket;
    private volatile boolean serverRunning = false;

    public SonamLinkManager(Context ctx, Listener listener) {
        this.ctx = ctx.getApplicationContext();
        this.listener = listener;
    }

    public void start() {
        startRemoteServer();
        if (scheduler == null || scheduler.isShutdown()) {
            scheduler = Executors.newSingleThreadScheduledExecutor();
            scheduler.scheduleWithFixedDelay(this::sendHeartbeatOnce, 2, 6, TimeUnit.SECONDS);
        }
    }

    public void stop() {
        serverRunning = false;
        if (serverSocket != null) {
            try { serverSocket.close(); } catch (Exception ignored) {}
            serverSocket = null;
        }
        if (scheduler != null) {
            scheduler.shutdownNow();
            scheduler = null;
        }
    }

    public String getCoreUrl() {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("core_url", "").trim();
    }

    public String getHostName() {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString("core_host_name", "PREET");
    }

    public void disconnect() {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .remove("core_url")
                .remove("core_host_name")
                .putBoolean("paired_verified", false)
                .apply();
        main.post(() -> listener.onLinkStatusChanged(false, ""));
    }

    public String getLocalWifiIp() {
        String fallback = "127.0.0.1";
        try {
            for (NetworkInterface nif : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!nif.isUp() || nif.isLoopback()) continue;
                String name = nif.getName().toLowerCase(Locale.ROOT);
                for (InetAddress addr : Collections.list(nif.getInetAddresses())) {
                    if (addr instanceof Inet4Address && !addr.isLoopbackAddress()) {
                        String ip = addr.getHostAddress();
                        if (name.contains("wlan") || name.contains("ap") || name.contains("eth")) return ip;
                        fallback = ip;
                    }
                }
            }
        } catch (Exception ignored) {}
        return fallback;
    }

    public void autoDiscover(boolean quiet) {
        if (!discovering.compareAndSet(false, true)) return;
        if (!quiet) main.post(() -> listener.onSpeak("Searching for PREET on Wi-Fi, Sir."));
        new Thread(() -> {
            try {
                String localIp = getLocalWifiIp();
                try (DatagramSocket sock = new DatagramSocket()) {
                    sock.setBroadcast(true);
                    sock.setSoTimeout(1500);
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
                    String foundUrl = obj.optString("core_url", "").trim();
                    if (!foundUrl.isEmpty()) {
                        String hostName = obj.optString("host", "PREET");
                        saveFoundCore(foundUrl, hostName, quiet);
                        return;
                    }
                } catch (Exception ignored) {}

                if (!quiet && localIp.contains(".") && !"127.0.0.1".equals(localIp)) {
                    String prefix = localIp.substring(0, localIp.lastIndexOf('.') + 1);
                    AtomicReference<String> foundUrlRef = new AtomicReference<>("");
                    AtomicReference<String> foundHostRef = new AtomicReference<>("PREET");
                    ExecutorService pool = Executors.newFixedThreadPool(8);
                    CountDownLatch latch = new CountDownLatch(254);
                    for (int host = 1; host <= 254; host++) {
                        final String cand = "http://" + prefix + host + ":8765";
                        pool.submit(() -> {
                            try {
                                if (!foundUrlRef.get().isEmpty()) return;
                                HttpURLConnection conn = (HttpURLConnection) new URL(cand + "/api/v1/health").openConnection();
                                conn.setConnectTimeout(260);
                                conn.setReadTimeout(260);
                                if (conn.getResponseCode() == 200) {
                                    JSONObject ho = new JSONObject(readStream(conn.getInputStream()));
                                    if ("PREET".equalsIgnoreCase(ho.optString("product", ""))) {
                                        if (foundUrlRef.compareAndSet("", cand)) {
                                            foundHostRef.set(ho.optString("host", "PREET"));
                                        }
                                    }
                                }
                            } catch (Exception ignored) {
                            } finally {
                                latch.countDown();
                            }
                        });
                    }
                    try { latch.await(4, TimeUnit.SECONDS); } catch (Exception ignored) {}
                    pool.shutdownNow();
                    if (!foundUrlRef.get().isEmpty()) {
                        saveFoundCore(foundUrlRef.get(), foundHostRef.get(), quiet);
                        return;
                    }
                }
                if (!quiet) {
                    main.post(() -> listener.onSpeak("Could not find PREET on Wi-Fi. Ensure both devices share the same Wi-Fi or Hotspot, Sir."));
                }
            } finally {
                discovering.set(false);
            }
        }).start();
    }

    private void saveFoundCore(String url, String hostName, boolean quiet) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putString("core_url", url)
                .putString("core_host_name", hostName)
                .apply();
        main.post(() -> {
            listener.onDiscovered(url, hostName);
            if (!quiet) listener.onSpeak("Found " + hostName + ". Enter the 6-digit random code to pair, Sir.");
        });
    }

    public void verifyPairing(String baseUrl, String code, Runnable onPairedUi) {
        String cleanUrl = baseUrl == null ? "" : baseUrl.trim().replaceAll("/+$", "");
        String cleanCode = code == null ? "" : code.trim();
        if (cleanUrl.isEmpty() || cleanCode.isEmpty()) {
            main.post(() -> listener.onSpeak("Please enter both Core URL and the 6-digit code, Sir."));
            return;
        }
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString("core_url", cleanUrl).apply();
        new Thread(() -> {
            try {
                String deviceLabel = (Build.MODEL != null && !Build.MODEL.isEmpty()) ? Build.MODEL : "Android Phone";
                JSONObject body = new JSONObject();
                body.put("code", cleanCode);
                body.put("device_id", "sonam-android");
                body.put("label", deviceLabel);
                body.put("bt_name", deviceLabel);
                body.put("platform", "android");
                body.put("node_role", "sonam");
                body.put("endpoint_url", "http://" + getLocalWifiIp() + ":8766");

                HttpURLConnection conn = (HttpURLConnection) new URL(cleanUrl + "/api/v1/pairing/verify").openConnection();
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setConnectTimeout(4000);
                conn.setReadTimeout(4000);
                conn.setDoOutput(true);
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body.toString().getBytes("UTF-8"));
                }
                if (conn.getResponseCode() == 200) {
                    String hostName = getHostName();
                    try {
                        HttpURLConnection hc = (HttpURLConnection) new URL(cleanUrl + "/api/v1/health").openConnection();
                        hc.setConnectTimeout(2000);
                        hc.setReadTimeout(2000);
                        if (hc.getResponseCode() == 200) {
                            JSONObject ho = new JSONObject(readStream(hc.getInputStream()));
                            hostName = ho.optString("host", hostName);
                        }
                    } catch (Exception ignored) {}
                    ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                            .putBoolean("paired_verified", true)
                            .putString("core_host_name", hostName)
                            .apply();
                    final String fn = hostName;
                    main.post(() -> {
                        listener.onLinkStatusChanged(true, fn);
                        if (onPairedUi != null) onPairedUi.run();
                        listener.onSpeak("Connected and paired with " + fn + ", Sir.");
                    });
                    sendHeartbeatOnce();
                } else {
                    main.post(() -> {
                        listener.onLinkStatusChanged(false, "");
                        listener.onSpeak("Invalid or expired pairing code, Sir.");
                    });
                }
            } catch (Exception e) {
                main.post(() -> {
                    listener.onLinkStatusChanged(false, "");
                    listener.onSpeak("Sir, Preet is not reachable at that address.");
                });
            }
        }).start();
    }

    public void forwardTask(String cmd, String overrideTarget) {
        String baseUrl = getCoreUrl().replaceAll("/+$", "");
        if (baseUrl.isEmpty()) {
            main.post(() -> listener.onSpeak("Sir, Preet is not connected."));
            return;
        }
        new Thread(() -> {
            try {
                JSONObject body = new JSONObject();
                body.put("input", cmd);
                body.put("input_source", "voice");
                if (overrideTarget != null && !overrideTarget.isEmpty()) {
                    body.put("override_target", overrideTarget);
                }
                HttpURLConnection conn = (HttpURLConnection) new URL(baseUrl + "/api/v1/tasks").openConnection();
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setConnectTimeout(4000);
                conn.setReadTimeout(6000);
                conn.setDoOutput(true);
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body.toString().getBytes("UTF-8"));
                }
                JSONObject resp = new JSONObject(readStream(conn.getInputStream()));
                String reply = resp.optString("speak_text", resp.optString("result_message", resp.optString("message", "Done, Sir.")));
                main.post(() -> listener.onSpeak(reply));
            } catch (Exception e) {
                main.post(() -> listener.onSpeak("Sir, Preet is not connected."));
            }
        }).start();
    }

    private void sendHeartbeatOnce() {
        String baseUrl = getCoreUrl().replaceAll("/+$", "");
        if (baseUrl.isEmpty() || !hbInFlight.compareAndSet(false, true)) return;
        try {
            BatteryManager bm = (BatteryManager) ctx.getSystemService(Context.BATTERY_SERVICE);
            int bat = bm != null ? bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) : -1;
            boolean charging = bm != null && bm.isCharging();
            double freeGb = 0.0;
            try {
                StatFs sf = new StatFs(Environment.getDataDirectory().getPath());
                freeGb = Math.round((sf.getAvailableBytes() / (1024.0 * 1024.0 * 1024.0)) * 100.0) / 100.0;
            } catch (Exception ignored) {}

            String deviceLabel = (Build.MODEL != null && !Build.MODEL.isEmpty()) ? Build.MODEL : "Android Phone";
            JSONObject hb = new JSONObject();
            hb.put("node_id", "sonam-android");
            hb.put("label", deviceLabel);
            hb.put("bt_name", deviceLabel);
            hb.put("node_role", "sonam");
            hb.put("platform", "android");
            hb.put("battery_pct", bat);
            hb.put("is_charging", charging);
            hb.put("storage_free_gb", freeGb);
            hb.put("rssi_ema", -55.0);
            hb.put("endpoint_url", "http://" + getLocalWifiIp() + ":8766");

            HttpURLConnection conn = (HttpURLConnection) new URL(baseUrl + "/api/v1/devices/heartbeat").openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setConnectTimeout(2800);
            conn.setReadTimeout(2800);
            conn.setDoOutput(true);
            try (OutputStream os = conn.getOutputStream()) {
                os.write(hb.toString().getBytes("UTF-8"));
            }
            boolean ok = conn.getResponseCode() == 200;
            String host = getHostName();
            main.post(() -> listener.onLinkStatusChanged(ok, host));
        } catch (Exception ignored) {
            main.post(() -> listener.onLinkStatusChanged(false, ""));
        } finally {
            hbInFlight.set(false);
        }
    }

    private void startRemoteServer() {
        if (serverRunning) return;
        serverRunning = true;
        new Thread(() -> {
            try {
                serverSocket = new ServerSocket(8766);
                while (serverRunning) {
                    Socket s = serverSocket.accept();
                    new Thread(() -> handleSocket(s)).start();
                }
            } catch (Exception ignored) {}
        }).start();
    }

    private void handleSocket(Socket client) {
        try (Socket s = client) {
            InputStream is = s.getInputStream();
            ByteArrayOutputStream hdr = new ByteArrayOutputStream();
            int p3 = -1, p2 = -1, p1 = -1, b;
            while ((b = is.read()) != -1) {
                hdr.write(b);
                if (p3 == '\r' && p2 == '\n' && p1 == '\r' && b == '\n') break;
                if (hdr.size() > 16384) break;
                p3 = p2; p2 = p1; p1 = b;
            }
            int len = 0;
            for (String line : hdr.toString("UTF-8").split("\r\n")) {
                if (line.toLowerCase(Locale.ROOT).startsWith("content-length:")) {
                    len = Integer.parseInt(line.substring(15).trim());
                }
            }
            byte[] buf = new byte[Math.max(0, Math.min(32768, len))];
            int got = 0;
            while (got < buf.length) {
                int r = is.read(buf, got, buf.length - got);
                if (r < 0) break;
                got += r;
            }
            JSONObject req = got > 0 ? new JSONObject(new String(buf, 0, got, "UTF-8")) : new JSONObject();
            String cmd = req.optString("input", "").trim();
            JSONObject resp = new JSONObject();
            resp.put("ok", !cmd.isEmpty());
            resp.put("state", "SUCCEEDED");
            resp.put("result_message", cmd.isEmpty() ? "Empty remote command" : "Executed: " + cmd);
            resp.put("speak_text", cmd.isEmpty() ? "Empty remote command" : "Done, Sir.");
            if (!cmd.isEmpty()) {
                main.post(() -> listener.onRemoteCommand(cmd));
            }
            byte[] out = resp.toString().getBytes("UTF-8");
            OutputStream os = s.getOutputStream();
            os.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: " + out.length + "\r\n\r\n").getBytes("UTF-8"));
            os.write(out);
            os.flush();
        } catch (Exception ignored) {}
    }

    private static String readStream(InputStream is) throws Exception {
        BufferedReader br = new BufferedReader(new InputStreamReader(is));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = br.readLine()) != null) sb.append(line);
        return sb.toString();
    }
}
