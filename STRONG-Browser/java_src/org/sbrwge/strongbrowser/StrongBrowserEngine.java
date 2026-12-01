package org.sbrwge.strongbrowser;

import android.app.Activity;
import android.graphics.Bitmap;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.webkit.CookieManager;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import java.io.ByteArrayInputStream;
import java.io.UnsupportedEncodingException;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * STRONG-Browser Hardened WebView Engine (IP-Only Shield + Real-Time Threat Intel).
 *
 * [FREE WORLD & DISCLAIMER]
 * AI-KM / SBRW-GE STRONG-Browser è un progetto Free World (GNU GPLv3).
 * Chiunque può sviluppare o migliorare il sistema/programma. Lo sviluppatore
 * e il progetto AI-KM non sono responsabili per eventuali malfunzionamenti
 * o danni diretti/indiretti a persone, dispositivi o proprietà.
 */
public class StrongBrowserEngine {

    public static final String HOME_URL = "https://www.google.com";

    private static final boolean NATIVE_READY;

    static {
        boolean loaded = false;
        try {
            System.loadLibrary("strong_shield");
            nativeInit();
            loaded = true;
        } catch (UnsatisfiedLinkError e) {
            loaded = false;
        }
        NATIVE_READY = loaded;
    }

    public static native void nativeInit();
    public static native boolean nativeShouldBlock(String url);
    public static native String nativeSanitizeUrl(String url);

    // Chrome Android Frozen UA (maschera il modello reale evitando blocchi anti-bot Google)
    private static final String FROZEN_CHROME_UA =
            "Mozilla/5.0 (Linux; Android 14; K) AppleWebKit/537.36 "
            + "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36";

    // Schemi bloccati a monte (allineati 1:1 con main.py v1.1.1)
    private static final Set<String> BLOCKED_SCHEMES = Collections.unmodifiableSet(
            new HashSet<>(Arrays.asList(
                    "javascript", "file", "data", "vbscript", "intent", "content",
                    "blob", "about", "chrome", "ftp", "tel", "mailto", "view-source",
                    "filesystem", "market", "sms", "smsto", "geo"
            ))
    );
    private static final Pattern SCHEME_PATTERN = Pattern.compile("^([a-zA-Z][a-zA-Z0-9+.-]*):");
    private static final Pattern HOST_PORT_PATTERN = Pattern.compile("^([a-zA-Z0-9.-]+):(\\d{1,5})(?:[/?#].*)?$");
    private static final Pattern CTRL_CHARS_PATTERN = Pattern.compile("[\\x00-\\x1f\\x7f]+");

    // Hardening JS stealth: guardia via Symbol non-enumerabile (zero impronta su Object.keys(window))
    private static final String ANTI_FINGERPRINT_JS =
            "(function(){"
            + "const k=Symbol.for('strong.v1');"
            + "if(window[k])return;"
            + "try{Object.defineProperty(window,k,{value:true,enumerable:false,configurable:false});}catch(e){}"
            + "const noop=function(){return Promise.reject(new Error('Blocked'));};"
            + "try{Object.defineProperty(window,'RTCPeerConnection',{value:undefined,configurable:false});}catch(e){}"
            + "try{Object.defineProperty(window,'webkitRTCPeerConnection',{value:undefined,configurable:false});}catch(e){}"
            + "try{if(navigator.sendBeacon){navigator.sendBeacon=function(){return true;};}}catch(e){}"
            + "try{if(navigator.getBattery){navigator.getBattery=noop;}}catch(e){}"
            + "try{Object.defineProperty(navigator,'deviceMemory',{get:()=>8});}catch(e){}"
            + "try{Object.defineProperty(navigator,'hardwareConcurrency',{get:()=>8});}catch(e){}"
            + "try{Object.defineProperty(navigator,'doNotTrack',{get:()=>'1'});}catch(e){}"
            + "try{window.addEventListener('deviceorientation',e=>e.stopImmediatePropagation(),true);}catch(e){}"
            + "try{window.addEventListener('devicemotion',e=>e.stopImmediatePropagation(),true);}catch(e){}"
            + "})();";

    private final Activity activity;
    private final AtomicLong navigationEpoch = new AtomicLong(0);

    private WebView webView;
    private volatile String currentUrl = HOME_URL;
    private volatile int currentProgress = 0;
    private volatile boolean pendingHistoryClear = false;
    private volatile boolean destroyed = false;
    private volatile int lastTopMarginPx = 0;
    private volatile int lastBottomMarginPx = 0;

    public StrongBrowserEngine(Activity activity) {
        this.activity = activity;
    }

    private boolean isUiInteractive() {
        return activity != null && !destroyed && !activity.isFinishing() && !activity.isDestroyed();
    }

    private void runSafelyOnUi(final Runnable task) {
        if (!isUiInteractive()) return;
        activity.runOnUiThread(() -> {
            if (isUiInteractive()) {
                task.run();
            }
        });
    }

    /**
     * Percorso dedicato a panicWipe/destroy: esegue sempre il cleanup anche durante
     * la chiusura dell'Activity (quando isFinishing() è già true).
     */
    private void runCleanupOnUi(final Runnable task) {
        if (activity == null) return;
        activity.runOnUiThread(task);
    }

    private static String safeNativeSanitize(String normalizedUrl) {
        if (!NATIVE_READY || normalizedUrl == null || normalizedUrl.isEmpty()) {
            return normalizedUrl != null ? normalizedUrl : HOME_URL;
        }
        try {
            String sanitized = nativeSanitizeUrl(normalizedUrl);
            if (sanitized != null && !sanitized.isEmpty()) {
                return sanitized;
            }
        } catch (Throwable ignored) {
            // Fallback trasparente all'URL normalizzato in Java
        }
        return normalizedUrl;
    }

    private static boolean safeNativeShouldBlock(String url) {
        if (!NATIVE_READY || url == null || url.isEmpty()) {
            return false;
        }
        try {
            return nativeShouldBlock(url);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static String stripLeadingSlashes(String s) {
        int i = 0;
        while (i < s.length() && s.charAt(i) == '/') {
            i++;
        }
        return s.substring(i);
    }

    /**
     * Normalizza e valida in sicurezza qualsiasi URL/query utente (allowlist allineata 1:1 con main.py).
     */
    public static String normalizeAndValidateUrl(String rawUrl) {
        if (rawUrl == null) return HOME_URL;
        String text = CTRL_CHARS_PATTERN.matcher(rawUrl).replaceAll("").trim();
        if (text.isEmpty()) return HOME_URL;

        String lower = text.toLowerCase(Locale.ROOT);

        // 1. Schemi web espliciti con // (upgrade forzato a HTTPS e rimozione slash multipli)
        if (lower.startsWith("https://")) {
            String rest = stripLeadingSlashes(text.substring(8));
            return rest.isEmpty() ? HOME_URL : "https://" + rest;
        }
        if (lower.startsWith("http://")) {
            String rest = stripLeadingSlashes(text.substring(7));
            return rest.isEmpty() ? HOME_URL : "https://" + rest;
        }

        // 2. Riconoscimento host:porta valido (es. example.com:8443/api) prima del check schemi
        if (!text.contains(" ")) {
            Matcher hp = HOST_PORT_PATTERN.matcher(text);
            if (hp.matches()) {
                String hostPart = hp.group(1);
                int portNum = Integer.parseInt(hp.group(2));
                if (hostPart.contains(".")
                        && !hostPart.startsWith(".")
                        && !hostPart.endsWith(".")
                        && !hostPart.contains("..")
                        && portNum >= 1 && portNum <= 65535) {
                    return "https://" + text;
                }
            }
        }

        // 3. Allowlist schemi: blocca schemi pericolosi, URI con '://' e schemi compatti non-web
        Matcher m = SCHEME_PATTERN.matcher(text);
        if (m.find()) {
            String scheme = m.group(1).toLowerCase(Locale.ROOT);
            String rest = text.substring(m.end());
            if ("http".equals(scheme) || "https".equals(scheme)) {
                String cleanedRest = stripLeadingSlashes(rest);
                if (cleanedRest.isEmpty() || cleanedRest.contains(" ")) {
                    return HOME_URL;
                }
                return "https://" + cleanedRest;
            }
            if (BLOCKED_SCHEMES.contains(scheme)
                    || rest.startsWith("//")
                    || (!text.contains(" ") && !scheme.contains("."))) {
                return HOME_URL;
            }
        }

        // 4. Dominio diretto vs query di ricerca Google pulita
        String hostCandidate = text.split("[/?#]", 2)[0];
        if (hostCandidate.contains(".")
                && !text.contains(" ")
                && !hostCandidate.startsWith(".")
                && !hostCandidate.endsWith(".")
                && !hostCandidate.contains("..")) {
            return "https://" + text;
        }

        try {
            return HOME_URL + "/search?q=" + URLEncoder.encode(text, StandardCharsets.UTF_8.name());
        } catch (UnsupportedEncodingException e) {
            return HOME_URL;
        }
    }

    /**
     * Escape HTML difensivo per prevenire XSS riflesso nella pagina offline di blocco 403.
     */
    public static String escapeHtml(String input) {
        if (input == null) return "";
        StringBuilder sb = new StringBuilder(input.length() + 16);
        for (int i = 0; i < input.length(); i++) {
            char c = input.charAt(i);
            switch (c) {
                case '&': sb.append("&amp;"); break;
                case '<': sb.append("&lt;"); break;
                case '>': sb.append("&gt;"); break;
                case '"': sb.append("&quot;"); break;
                case '\'': sb.append("&#39;"); break;
                default: sb.append(c);
            }
        }
        return sb.toString();
    }

    private static WebResourceResponse buildMainFrameBlockResponse(String blockedHost) {
        String safeHost = escapeHtml(blockedHost != null ? blockedHost : "sconosciuto");
        String html = "<!doctype html><html><head><meta charset='utf-8'>"
                + "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                + "<style>body{background:#061014;color:#e6f7f0;font-family:sans-serif;"
                + "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:20px;}"
                + ".card{border:1px solid #00f28c;border-radius:10px;padding:20px;max-width:420px;background:#0a191f;}"
                + "h2{color:#ff3b5c;margin-top:0;font-size:18px;}"
                + "code{color:#00f28c;word-break:break-all;font-size:13px;}"
                + "p{font-size:13px;line-height:1.45;color:#b8d8cc;}</style></head><body>"
                + "<div class='card'><h2>STRONG-SHIELD: Connessione Bloccata</h2>"
                + "<p>Il motore C++17 ha intercettato e bloccato questo dominio prima dell'apertura del socket "
                + "(Malware / Phishing / Botnet C2 / Tracker):</p>"
                + "<code>" + safeHost + "</code>"
                + "<p>Usa il pulsante Indietro o inserisci un nuovo indirizzo.</p></div></body></html>";

        Map<String, String> headers = new HashMap<>();
        headers.put("X-Strong-Shield", "Blocked-MainFrame");
        headers.put("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'");
        return new WebResourceResponse(
                "text/html",
                "utf-8",
                403,
                "Forbidden",
                headers,
                new ByteArrayInputStream(html.getBytes(StandardCharsets.UTF_8))
        );
    }

    private static WebResourceResponse buildSubresourceBlockResponse() {
        Map<String, String> headers = Collections.singletonMap("X-Strong-Shield", "Blocked");
        return new WebResourceResponse(
                "text/plain",
                "utf-8",
                204,
                "No Content",
                headers,
                new ByteArrayInputStream(new byte[0])
        );
    }

    private void createAndAttachWebView(int topMarginPx, int bottomMarginPx) {
        lastTopMarginPx = Math.max(0, topMarginPx);
        lastBottomMarginPx = Math.max(0, bottomMarginPx);

        webView = new WebView(activity);
        configureHardenedSettings(webView);
        configurePrivacyClients(webView);

        FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
        );
        params.topMargin = lastTopMarginPx;
        params.bottomMargin = lastBottomMarginPx;

        activity.addContentView(webView, params);
    }

    public void attach(final int topMarginPx, final int bottomMarginPx, final String initialUrl) {
        runSafelyOnUi(() -> {
            if (webView != null) {
                updateMargins(topMarginPx, bottomMarginPx);
                return;
            }
            createAndAttachWebView(topMarginPx, bottomMarginPx);
            loadCleanUrl(initialUrl);
        });
    }

    public void updateMargins(final int topMarginPx, final int bottomMarginPx) {
        runSafelyOnUi(() -> {
            lastTopMarginPx = Math.max(0, topMarginPx);
            lastBottomMarginPx = Math.max(0, bottomMarginPx);
            if (webView == null) return;
            ViewGroup.LayoutParams raw = webView.getLayoutParams();
            if (raw instanceof FrameLayout.LayoutParams) {
                FrameLayout.LayoutParams lp = (FrameLayout.LayoutParams) raw;
                lp.topMargin = lastTopMarginPx;
                lp.bottomMargin = lastBottomMarginPx;
                webView.setLayoutParams(lp);
            }
        });
    }

    @SuppressWarnings("deprecation")
    private void configureHardenedSettings(WebView wv) {
        // Impedisce ispezione DOM/cookie da strumenti esterni via ADB
        WebView.setWebContentsDebuggingEnabled(false);

        WebSettings s = wv.getSettings();

        // Compatibilità Google Search & Web App AI (JS attivo, identità blindata)
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(false);

        // Zero cache su disco e zero salvataggio form/password
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setSaveFormData(false);

        // Isolamento totale dal filesystem (inclusi dispositivi API 24-29) e sensori Android
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setAllowFileAccessFromFileURLs(false);
        s.setAllowUniversalAccessFromFileURLs(false);
        s.setGeolocationEnabled(false);
        s.setSupportMultipleWindows(false);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        s.setMediaPlaybackRequiresUserGesture(true);

        // User-Agent Chrome standard congelato (zero leak modello dispositivo)
        s.setUserAgentString(FROZEN_CHROME_UA);

        // Enforcement HTTPS stretto per tutte le sub-risorse
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);

        // Disattiva telemetria Google Safe Browsing (evita invio hash URL a Google)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            s.setSafeBrowsingEnabled(false);
        }

        // Cookie: 1st-party in sessione per funzionamento siti, 3rd-party sempre bloccati
        CookieManager cm = CookieManager.getInstance();
        cm.setAcceptCookie(true);
        cm.setAcceptThirdPartyCookies(wv, false);

        wv.setLayerType(View.LAYER_TYPE_HARDWARE, null);
    }

    private void detachAndDestroyWebViewInstance(WebView target) {
        if (target == null) return;
        try {
            target.stopLoading();
            target.clearCache(true);
            target.clearHistory();
            ViewParent parent = target.getParent();
            if (parent instanceof ViewGroup) {
                ((ViewGroup) parent).removeView(target);
            }
            target.destroy();
        } catch (Exception ignored) {
            // Cleanup difensivo
        }
    }

    private void configurePrivacyClients(WebView wv) {
        wv.setWebViewClient(new WebViewClient() {

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                if (request == null || request.getUrl() == null) {
                    return super.shouldInterceptRequest(view, request);
                }
                Uri uri = request.getUrl();
                String url = uri.toString();

                // Chiamata JNI diretta C++17 (Zero Python GIL, thread-safe e null-safe)
                if (safeNativeShouldBlock(url)) {
                    if (request.isForMainFrame()) {
                        return buildMainFrameBlockResponse(uri.getHost());
                    }
                    return buildSubresourceBlockResponse();
                }
                return super.shouldInterceptRequest(view, request);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (request == null || request.getUrl() == null) return false;
                Uri uri = request.getUrl();
                String scheme = uri.getScheme();

                // Blocca schemi pericolosi (intent://, file://, javascript://) anche negli iframe
                if (!"https".equalsIgnoreCase(scheme) && !"http".equalsIgnoreCase(scheme)) {
                    return true;
                }

                // Non dirottare la pagina principale quando la navigazione proviene da un <iframe>
                if (!request.isForMainFrame()) {
                    return false;
                }

                String raw = uri.toString();
                String normalized = normalizeAndValidateUrl(raw);
                String sanitized = safeNativeSanitize(normalized);

                if (!sanitized.equals(raw)) {
                    loadCleanUrl(sanitized);
                    return true;
                }
                return false;
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap favicon) {
                super.onPageStarted(view, url, favicon);
                if (url != null && !"about:blank".equals(url)) {
                    currentUrl = url;
                }
                view.evaluateJavascript(ANTI_FINGERPRINT_JS, null);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                if (url != null && !"about:blank".equals(url)) {
                    currentUrl = url;
                    if (pendingHistoryClear) {
                        pendingHistoryClear = false;
                        view.clearHistory();
                    }
                }
                view.evaluateJavascript(ANTI_FINGERPRINT_JS, null);
            }

            @Override
            public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
                // Zero tolleranza per certificati invalidi o MITM
                handler.cancel();
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                // Previene il crash dell'intera app su API 26-34 in caso di OOM/crash del renderer
                if (view == webView) {
                    webView = null;
                }
                detachAndDestroyWebViewInstance(view);
                if (isUiInteractive()) {
                    createAndAttachWebView(lastTopMarginPx, lastBottomMarginPx);
                    loadCleanUrl(HOME_URL);
                }
                return true;
            }
        });

        wv.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int newProgress) {
                currentProgress = newProgress;
            }

            @Override
            public void onGeolocationPermissionsShowPrompt(
                    String origin, GeolocationPermissions.Callback callback) {
                // Nega sempre la geolocalizzazione senza mostrare prompt
                if (callback != null) {
                    callback.invoke(origin, false, false);
                }
            }

            @Override
            public void onPermissionRequest(PermissionRequest request) {
                // Nega sempre camera, microfono, MIDI e identificativi DRM/EME
                if (request != null) {
                    request.deny();
                }
            }
        });
    }

    private void loadCleanUrlImmediate(String rawUrl) {
        if (webView == null || rawUrl == null) return;
        String normalized = normalizeAndValidateUrl(rawUrl);
        String finalUrl = safeNativeSanitize(normalized);

        Map<String, String> cleanHeaders = new HashMap<>();
        cleanHeaders.put("DNT", "1");
        cleanHeaders.put("Sec-GPC", "1");
        webView.loadUrl(finalUrl, cleanHeaders);
    }

    public void loadCleanUrl(final String rawUrl) {
        final long epoch = navigationEpoch.incrementAndGet();
        runSafelyOnUi(() -> {
            if (navigationEpoch.get() != epoch) return;
            loadCleanUrlImmediate(rawUrl);
        });
    }

    public void goBack() {
        runSafelyOnUi(() -> {
            if (webView != null && webView.canGoBack()) {
                webView.goBack();
            }
        });
    }

    public void reload() {
        runSafelyOnUi(() -> {
            if (webView != null) webView.reload();
        });
    }

    /**
     * PANIC WIPE: Distruzione sequenziale garantita di cookie, storage, cache e cronologia.
     * Esegue sempre la pulizia dei dati anche durante la chiusura dell'Activity (on_stop),
     * e serializza eventuali wipe ravvicinati tramite navigationEpoch.
     */
    public void panicWipe(final String resetUrl) {
        final long epoch = navigationEpoch.incrementAndGet();
        final boolean shouldReload = resetUrl != null && !resetUrl.trim().isEmpty();

        runCleanupOnUi(() -> {
            try {
                if (webView != null) {
                    webView.stopLoading();
                }
                WebStorage.getInstance().deleteAllData();

                CookieManager cm = CookieManager.getInstance();
                cm.removeAllCookies(removed -> runCleanupOnUi(() -> {
                    try {
                        cm.flush();
                        // Ignora il reload se è già intervenuta una navigazione o un nuovo wipe
                        if (navigationEpoch.get() != epoch) return;

                        currentUrl = HOME_URL;
                        currentProgress = 0;

                        if (webView == null) return;

                        webView.clearCache(true);
                        webView.clearFormData();
                        webView.clearHistory();

                        if (shouldReload && isUiInteractive()) {
                            pendingHistoryClear = true;
                            loadCleanUrlImmediate(resetUrl);
                        } else {
                            pendingHistoryClear = false;
                            if (isUiInteractive()) {
                                webView.loadUrl("about:blank");
                                webView.clearHistory();
                            }
                        }
                    } catch (Exception ignored) {
                        // Garanzia di non-crash durante il completamento del wipe
                    }
                }));
            } catch (Exception ignored) {
                // Garanzia di non-crash durante il wipe d'emergenza
            }
        });
    }

    /**
     * Rilascio completo delle risorse native Chromium alla chiusura definitiva dell'Activity.
     */
    public void destroy() {
        destroyed = true;
        navigationEpoch.incrementAndGet();
        runCleanupOnUi(() -> {
            WebView target = webView;
            webView = null;
            detachAndDestroyWebViewInstance(target);
        });
    }

    public String getCurrentUrl() {
        return currentUrl;
    }

    public int getProgress() {
        return currentProgress;
    }

    public boolean isNativeShieldReady() {
        return NATIVE_READY;
    }
}
