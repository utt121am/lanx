package com.lanx.app;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.MulticastSocket;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Map;

import javax.crypto.Mac;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;

public class MainActivity extends Activity {
    private static final int FILE_CHOOSER_CODE = 1001;
    private static final int DISCOVERY_PORT = 45231;
    private static final String MULTICAST_ADDR = "239.255.42.99";
    private static final byte[] SALT = "LanX-v3-network-secret".getBytes(StandardCharsets.UTF_8);

    private LinearLayout connectScreen;
    private LinearLayout webContainer;
    private LinearLayout peersList;
    private EditText urlInput;
    private EditText passcodeInput;
    private TextView statusText;
    private TextView webHeaderTitle;
    private WebView webView;

    private ValueCallback<Uri[]> filePathCallback;
    private volatile boolean running = true;
    private volatile byte[] authKeyBytes;
    private final Map<String, PeerInfo> peers = new LinkedHashMap<>();
    private final Handler uiHandler = new Handler(Looper.getMainLooper());
    private WifiManager.MulticastLock multicastLock;
    private DatagramSocket discoverySocket;

    private static class PeerInfo {
        String id;
        String name;
        String ip;
        int port;
        int portalPort = 4444;
        long lastSeen;
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        authKeyBytes = deriveAuthKey("");
        buildUi();
        startDiscoveryListener();
    }

    private void buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#0D1117"));
        root.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        // --- Connect / Discovery Screen ---
        ScrollView scroll = new ScrollView(this);
        scroll.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        connectScreen = new LinearLayout(this);
        connectScreen.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(20);
        connectScreen.setPadding(pad, dp(28), pad, pad);

        TextView title = new TextView(this);
        title.setText("LanX");
        title.setTextColor(Color.parseColor("#E6EDF3"));
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 28);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        connectScreen.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText("Connect to a LanX device on your Wi-Fi or paste a QR / unlock link.");
        subtitle.setTextColor(Color.parseColor("#8B949E"));
        subtitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        subtitle.setPadding(0, dp(4), 0, dp(18));
        connectScreen.addView(subtitle);

        // Card 1: Direct URL / QR Paste
        LinearLayout urlCard = makeCard();
        urlCard.addView(makeSectionTitle("Open LanX URL or Host IP"));

        urlInput = makeInput("http://192.168.1.10:8321/?connect=... or IP:port");
        urlCard.addView(urlInput);

        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        btnRow.setPadding(0, dp(10), 0, 0);

        Button openBtn = makeButton("Connect", "#2F81F7");
        openBtn.setOnClickListener(v -> openEnteredUrl());
        LinearLayout.LayoutParams lp1 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        lp1.rightMargin = dp(8);
        btnRow.addView(openBtn, lp1);

        Button pasteBtn = makeButton("Paste Link", "#1C2128");
        pasteBtn.setOnClickListener(v -> pasteFromClipboard());
        LinearLayout.LayoutParams lp2 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        btnRow.addView(pasteBtn, lp2);

        urlCard.addView(btnRow);
        connectScreen.addView(urlCard);

        // Card 2: Nearby LAN Hosts
        LinearLayout lanCard = makeCard();
        lanCard.addView(makeSectionTitle("Nearby LanX Hosts (Wi-Fi)"));

        passcodeInput = makeInput("Network passcode (leave blank if none)");
        passcodeInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        lanCard.addView(passcodeInput);

        Button applyPassBtn = makeButton("Apply Passcode & Scan", "#1C2128");
        LinearLayout.LayoutParams passLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        passLp.topMargin = dp(8);
        applyPassBtn.setOnClickListener(v -> {
            String code = passcodeInput.getText().toString();
            new Thread(() -> {
                authKeyBytes = deriveAuthKey(code);
                synchronized (peers) {
                    peers.clear();
                }
                uiHandler.post(() -> {
                    renderPeers();
                    Toast.makeText(this, "Passcode updated; scanning Wi-Fi...", Toast.LENGTH_SHORT).show();
                });
            }).start();
        });
        lanCard.addView(applyPassBtn, passLp);

        statusText = new TextView(this);
        statusText.setText("Listening for LanX beacons on Wi-Fi...");
        statusText.setTextColor(Color.parseColor("#8B949E"));
        statusText.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        statusText.setPadding(0, dp(10), 0, dp(6));
        lanCard.addView(statusText);

        peersList = new LinearLayout(this);
        peersList.setOrientation(LinearLayout.VERTICAL);
        lanCard.addView(peersList);
        connectScreen.addView(lanCard);

        scroll.addView(connectScreen);

        // --- WebView Container ---
        webContainer = new LinearLayout(this);
        webContainer.setOrientation(LinearLayout.VERTICAL);
        webContainer.setVisibility(View.GONE);
        webContainer.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        LinearLayout topBar = new LinearLayout(this);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setBackgroundColor(Color.parseColor("#161B22"));
        topBar.setPadding(dp(12), dp(8), dp(12), dp(8));

        Button backHostBtn = makeButton("Hosts", "#1C2128");
        backHostBtn.setOnClickListener(v -> showConnectScreen());
        topBar.addView(backHostBtn);

        webHeaderTitle = new TextView(this);
        webHeaderTitle.setTextColor(Color.parseColor("#E6EDF3"));
        webHeaderTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        webHeaderTitle.setTypeface(Typeface.DEFAULT_BOLD);
        webHeaderTitle.setPadding(dp(12), 0, dp(12), 0);
        LinearLayout.LayoutParams titleLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        topBar.addView(webHeaderTitle, titleLp);

        Button reloadBtn = makeButton("Reload", "#1C2128");
        reloadBtn.setOnClickListener(v -> webView.reload());
        topBar.addView(reloadBtn);

        webContainer.addView(topBar);

        webView = new WebView(this);
        webView.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        configureWebView();
        webContainer.addView(webView);

        root.addView(webContainer);
        root.addView(scroll);
        setContentView(root);
    }

    private void configureWebView() {
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setAllowFileAccess(false);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true);

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return false;
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (filePathCallback != null) {
                    filePathCallback.onReceiveValue(null);
                }
                filePathCallback = callback;
                Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType("*/*");
                intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                startActivityForResult(Intent.createChooser(intent, "Select files to share"), FILE_CHOOSER_CODE);
                return true;
            }
        });

        webView.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(String url, String userAgent, String contentDisposition,
                                        String mimeType, long contentLength) {
                try {
                    DownloadManager.Request req = new DownloadManager.Request(Uri.parse(url));
                    String cookies = CookieManager.getInstance().getCookie(url);
                    if (cookies != null) {
                        req.addRequestHeader("Cookie", cookies);
                    }
                    if (userAgent != null) {
                        req.addRequestHeader("User-Agent", userAgent);
                    }
                    String fname = URLUtil.guessFileName(url, contentDisposition, mimeType);
                    req.setTitle(fname);
                    req.setDescription("Downloading via LanX");
                    req.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                    req.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, fname);
                    DownloadManager dm = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
                    if (dm != null) {
                        dm.enqueue(req);
                        Toast.makeText(MainActivity.this, "Downloading " + fname + " to Downloads", Toast.LENGTH_SHORT).show();
                    }
                } catch (Exception e) {
                    Toast.makeText(MainActivity.this, "Download failed: " + e.getMessage(), Toast.LENGTH_LONG).show();
                }
            }
        });
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == FILE_CHOOSER_CODE) {
            if (filePathCallback == null) return;
            Uri[] results = null;
            if (resultCode == RESULT_OK && data != null) {
                ClipData clip = data.getClipData();
                if (clip != null) {
                    results = new Uri[clip.getItemCount()];
                    for (int i = 0; i < clip.getItemCount(); i++) {
                        results[i] = clip.getItemAt(i).getUri();
                    }
                } else if (data.getData() != null) {
                    results = new Uri[]{data.getData()};
                }
            }
            filePathCallback.onReceiveValue(results);
            filePathCallback = null;
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    public void onBackPressed() {
        if (webContainer.getVisibility() == View.VISIBLE) {
            if (webView.canGoBack()) {
                webView.goBack();
            } else {
                showConnectScreen();
            }
            return;
        }
        super.onBackPressed();
    }

    private void showConnectScreen() {
        webContainer.setVisibility(View.GONE);
        ((View) connectScreen.getParent()).setVisibility(View.VISIBLE);
    }

    private void openUrl(String url, String label) {
        webHeaderTitle.setText(label);
        ((View) connectScreen.getParent()).setVisibility(View.GONE);
        webContainer.setVisibility(View.VISIBLE);
        webView.loadUrl(url);
    }

    private void openEnteredUrl() {
        String raw = urlInput.getText().toString().trim();
        if (raw.isEmpty()) {
            Toast.makeText(this, "Enter a LanX URL or IP:port", Toast.LENGTH_SHORT).show();
            return;
        }
        if (!raw.startsWith("http://") && !raw.startsWith("https://")) {
            if (!raw.contains(":")) raw = raw + ":8321";
            raw = "http://" + raw;
        }
        openUrl(raw, Uri.parse(raw).getHost());
    }

    private void pasteFromClipboard() {
        android.content.ClipboardManager cm =
                (android.content.ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm != null && cm.hasPrimaryClip() && cm.getPrimaryClip() != null
                && cm.getPrimaryClip().getItemCount() > 0) {
            CharSequence txt = cm.getPrimaryClip().getItemAt(0).coerceToText(this);
            urlInput.setText(txt.toString().trim());
        }
    }

    private void startDiscoveryListener() {
        try {
            WifiManager wm = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            if (wm != null) {
                multicastLock = wm.createMulticastLock("lanx-discovery");
                multicastLock.setReferenceCounted(false);
                multicastLock.acquire();
            }
        } catch (Exception ignored) {}

        new Thread(() -> {
            try {
                MulticastSocket sock = new MulticastSocket(null);
                sock.setReuseAddress(true);
                sock.bind(new InetSocketAddress(DISCOVERY_PORT));
                sock.joinGroup(InetAddress.getByName(MULTICAST_ADDR));
                discoverySocket = sock;
                byte[] buf = new byte[4096];
                while (running) {
                    DatagramPacket pkt = new DatagramPacket(buf, buf.length);
                    sock.receive(pkt);
                    String msgStr = new String(pkt.getData(), pkt.getOffset(), pkt.getLength(), StandardCharsets.UTF_8);
                    handleBeacon(msgStr, pkt.getAddress().getHostAddress());
                }
            } catch (Exception e) {
                uiHandler.post(() -> statusText.setText("Discovery listener stopped: " + e.getMessage()));
            }
        }, "lanx-discovery").start();

        uiHandler.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (!running) return;
                long now = System.currentTimeMillis();
                boolean changed = false;
                synchronized (peers) {
                    Iterator<Map.Entry<String, PeerInfo>> it = peers.entrySet().iterator();
                    while (it.hasNext()) {
                        if (now - it.next().getValue().lastSeen > 8000) {
                            it.remove();
                            changed = true;
                        }
                    }
                }
                if (changed) renderPeers();
                uiHandler.postDelayed(this, 2000);
            }
        }, 2000);
    }

    private void handleBeacon(String jsonStr, String senderIp) {
        try {
            JSONObject obj = new JSONObject(jsonStr);
            String id = obj.optString("id", "");
            String name = obj.optString("name", "Device");
            int port = obj.optInt("port", 0);
            int portalPort = obj.optInt("portal_port", 4444);
            String ts = obj.optString("ts", "");
            String nonce = obj.optString("nonce", "");
            String sig = obj.optString("sig", "");
            if (id.isEmpty() || port < 1 || port > 65535 || sig.isEmpty()) return;

            double tsSec = Double.parseDouble(ts);
            if (Math.abs((System.currentTimeMillis() / 1000.0) - tsSec) > 300.0) return;

            String msg = "discover|" + id + "|" + name + "|" + port + "|" + ts + "|" + nonce;
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(authKeyBytes, "HmacSHA256"));
            String expected = toHex(mac.doFinal(msg.getBytes(StandardCharsets.UTF_8)));
            if (!MessageDigest.isEqual(
                    expected.getBytes(StandardCharsets.US_ASCII),
                    sig.getBytes(StandardCharsets.US_ASCII))) {
                return;
            }

            synchronized (peers) {
                PeerInfo p = peers.get(id);
                if (p == null) p = new PeerInfo();
                p.id = id;
                p.name = name;
                p.ip = senderIp;
                p.port = port;
                p.portalPort = (portalPort >= 1 && portalPort <= 65535) ? portalPort : 4444;
                p.lastSeen = System.currentTimeMillis();
                peers.put(id, p);
            }
            uiHandler.post(this::renderPeers);
        } catch (Exception ignored) {}
    }

    private void renderPeers() {
        peersList.removeAllViews();
        synchronized (peers) {
            if (peers.isEmpty()) {
                statusText.setText("Listening for LanX hosts on Wi-Fi...");
                return;
            }
            statusText.setText("Found " + peers.size() + " LanX host(s) on Wi-Fi:");
            for (PeerInfo p : peers.values()) {
                LinearLayout row = new LinearLayout(this);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setGravity(Gravity.CENTER_VERTICAL);
                row.setPadding(0, dp(8), 0, dp(8));

                TextView info = new TextView(this);
                info.setText(p.name + "\n" + p.ip + ":" + p.port);
                info.setTextColor(Color.parseColor("#E6EDF3"));
                info.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
                row.addView(info, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

                Button portalBtn = makeButton("Portal", "#1C2128");
                portalBtn.setOnClickListener(v -> openUrl("http://" + p.ip + ":" + p.portalPort + "/", p.name + " Portal"));
                LinearLayout.LayoutParams pLp = new LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
                pLp.rightMargin = dp(6);
                row.addView(portalBtn, pLp);

                Button openBtn = makeButton("Open", "#2F81F7");
                openBtn.setOnClickListener(v -> openUrl("http://" + p.ip + ":" + p.port + "/", p.name));
                row.addView(openBtn);

                peersList.addView(row);
            }
        }
    }

    private static byte[] deriveAuthKey(String passcode) {
        try {
            if (passcode == null || passcode.isEmpty()) {
                return MessageDigest.getInstance("SHA-256").digest(SALT);
            }
            PBEKeySpec spec = new PBEKeySpec(passcode.toCharArray(), SALT, 100_000, 256);
            SecretKeyFactory skf = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256");
            return skf.generateSecret(spec).getEncoded();
        } catch (Exception e) {
            return new byte[32];
        }
    }

    private static String toHex(byte[] bytes) {
        StringBuilder sb = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) {
            sb.append(Character.forDigit((b >> 4) & 0xF, 16));
            sb.append(Character.forDigit(b & 0xF, 16));
        }
        return sb.toString();
    }

    private LinearLayout makeCard() {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        int p = dp(16);
        card.setPadding(p, p, p, p);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor("#161B22"));
        bg.setCornerRadius(dp(10));
        bg.setStroke(dp(1), Color.parseColor("#30363D"));
        card.setBackground(bg);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(14);
        card.setLayoutParams(lp);
        return card;
    }

    private TextView makeSectionTitle(String text) {
        TextView tv = new TextView(this);
        tv.setText(text);
        tv.setTextColor(Color.parseColor("#E6EDF3"));
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setPadding(0, 0, 0, dp(10));
        return tv;
    }

    private EditText makeInput(String hint) {
        EditText et = new EditText(this);
        et.setHint(hint);
        et.setHintTextColor(Color.parseColor("#8B949E"));
        et.setTextColor(Color.parseColor("#E6EDF3"));
        et.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        et.setPadding(dp(12), dp(10), dp(12), dp(10));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor("#1C2128"));
        bg.setCornerRadius(dp(6));
        bg.setStroke(dp(1), Color.parseColor("#30363D"));
        et.setBackground(bg);
        return et;
    }

    private Button makeButton(String text, String hexColor) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        b.setPadding(dp(14), dp(8), dp(14), dp(8));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(Color.parseColor(hexColor));
        bg.setCornerRadius(dp(6));
        if ("#1C2128".equals(hexColor)) {
            bg.setStroke(dp(1), Color.parseColor("#30363D"));
        }
        b.setBackground(bg);
        return b;
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    @Override
    protected void onDestroy() {
        running = false;
        if (discoverySocket != null) {
            discoverySocket.close();
        }
        if (multicastLock != null && multicastLock.isHeld()) {
            multicastLock.release();
        }
        super.onDestroy();
    }
}
