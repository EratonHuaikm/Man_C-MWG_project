/**
 * Modulo: STRONG-Browser Native Privacy & Threat Intelligence Shield (C++17)
 * Architettura: Dual ABI (C ABI per ctypes/Test + JNI diretto per WebView I/O Thread)
 * Motore: Ricerca suffisso O(k), Bulk Loader bounded anti-OOM, Swap atomico, Barriere noexcept
 *
 * [FREE WORLD & DISCLAIMER]
 * AI-KM / SBRW-GE STRONG-Browser è un progetto Free World (GNU GPLv3).
 * Chiunque può sviluppare o migliorare il sistema/programma. Lo sviluppatore
 * e il progetto AI-KM non sono responsabili per eventuali malfunzionamenti
 * o danni diretti/indiretti a persone, dispositivi o proprietà.
 */

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <limits>
#include <mutex>
#include <shared_mutex>
#include <string>
#include <string_view>
#include <unordered_set>

#ifdef __ANDROID__
#include <jni.h>
#endif

namespace strong {

static constexpr uint32_t kDefaultMaxFeedEntries = 250000;
static constexpr uint32_t kHardMaxFeedEntries = 500000;
static constexpr std::streamoff kMaxFeedFileBytes = 32LL * 1024 * 1024;  // Cap Anti-OOM 32 MB
static constexpr size_t kLineBufferBytes = 1024;

// Regole chirurgiche integrate: bloccano telemetria/ad/pixel preservando Google Search & AI
static constexpr std::string_view kDefaultBlocked[] = {
    // Google Ads & Telemetry
    "google-analytics.com",
    "ssl.google-analytics.com",
    "analytics.google.com",
    "googletagmanager.com",
    "googletagservices.com",
    "googlesyndication.com",
    "pagead2.googlesyndication.com",
    "googleadservices.com",
    "adservice.google.com",
    "adservice.google.it",
    "doubleclick.net",
    "2mdn.net",
    "app-measurement.com",
    "firebaseinstallations.googleapis.com",
    "firebaselogging-pa.googleapis.com",
    // Social & Cross-Site Trackers
    "connect.facebook.net",
    "pixel.facebook.com",
    "graph.facebook.com",
    "analytics.tiktok.com",
    "ads-api.twitter.com",
    "analytics.twitter.com",
    "px.ads.linkedin.com",
    "snap.licdn.com",
    "bat.bing.com",
    // Ad Networks, Fingerprinting & Session Replay
    "scorecardresearch.com",
    "quantserve.com",
    "criteo.com",
    "criteo.net",
    "taboola.com",
    "outbrain.com",
    "amazon-adsystem.com",
    "adnxs.com",
    "rubiconproject.com",
    "pubmatic.com",
    "openx.net",
    "casalemedia.com",
    "hotjar.com",
    "hotjar.io",
    "fullstory.com",
    "clarity.ms",
    "mixpanel.com",
    "segment.io",
    "segment.com",
    "amplitude.com",
    "sentry.io",
    "bugsnag.com",
    "newrelic.com",
    "nr-data.net",
    "fpjs.io",
    "fingerprintjs.com",
    "datadoghq.com",
    "branch.io",
    "appsflyer.com",
    "adjust.com",
    "onesignal.com",
    "omtrdc.net",
    "demdex.net"
};

static constexpr std::string_view kTrackingParams[] = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid",
    "yclid", "mc_cid", "mc_eid", "igshid", "si", "ved", "ei", "gs_lcrp",
    "oq", "sxsrf", "sca_esv", "_ga", "_gl"
};

// Whitelist anti-avvelenamento (zero allocazioni via string_view)
static constexpr std::string_view kProtectedDomains[] = {
    "google.com",
    "www.google.com",
    "gemini.google.com",
    "accounts.google.com",
    "gstatic.com",
    "www.gstatic.com",
    "fonts.gstatic.com",
    "fonts.googleapis.com",
    "ajax.googleapis.com",
    "github.com",
    "raw.githubusercontent.com",
    "cdn.jsdelivr.net",
    "phishing.army",
    "urlhaus.abuse.ch",
    "localhost",
    "localdomain"
};

// Endpoint beacon/pixel bloccati via scansione zero-allocation fuori dal lock
static constexpr std::string_view kBeaconPatterns[] = {
    "/g/collect?",
    "/j/collect?",
    "/pagead/interaction",
    "/tr/?id="
};

struct ShieldState {
    std::shared_mutex list_mutex;
    std::unordered_set<std::string> blocked_domains;
    std::unordered_set<std::string> custom_domains;
    std::unordered_set<std::string> tracking_params;  // Immutabile dopo initialized==true
    std::atomic<bool> initialized{false};

    // Contatori atomici lock-free condivisi tra JNI (WebView) e C ABI (UI)
    std::atomic<uint64_t> total_inspected{0};
    std::atomic<uint64_t> blocked_requests{0};
    std::atomic<uint64_t> sanitized_urls{0};
    std::atomic<uint32_t> threat_feed_rules{0};
};

static ShieldState& state() {
    static ShieldState instance;
    return instance;
}

// Conversione ASCII pura: immune al locale C e preserva intatti i byte >= 0x80 (Modified UTF-8 JNI)
static inline char ascii_lower_char(char c) noexcept {
    return (c >= 'A' && c <= 'Z') ? static_cast<char>(c + ('a' - 'A')) : c;
}

static std::string to_lower_ascii(std::string_view input) {
    std::string out;
    out.reserve(input.size());
    for (char c : input) {
        out.push_back(ascii_lower_char(c));
    }
    return out;
}

// Ricerca case-insensitive ASCII zero-allocation (needle deve essere già lowercase)
static bool contains_ascii_icase(std::string_view haystack, std::string_view lower_needle) noexcept {
    if (lower_needle.empty() || haystack.size() < lower_needle.size()) {
        return false;
    }
    const size_t limit = haystack.size() - lower_needle.size();
    const char first = lower_needle[0];

    for (size_t i = 0; i <= limit; ++i) {
        if (ascii_lower_char(haystack[i]) == first) {
            bool match = true;
            for (size_t j = 1; j < lower_needle.size(); ++j) {
                if (ascii_lower_char(haystack[i + j]) != lower_needle[j]) {
                    match = false;
                    break;
                }
            }
            if (match) return true;
        }
    }
    return false;
}

static bool is_valid_domain_ascii(std::string_view d) noexcept {
    if (d.size() < 4 || d.size() > 253) return false;
    if (d.front() == '.' || d.back() == '.' || d.front() == '-' || d.back() == '-') {
        return false;
    }

    bool has_dot = false;
    char prev = '\0';
    size_t label_len = 0;

    for (char c : d) {
        if (c == '.') {
            if (prev == '.' || prev == '-' || label_len == 0 || label_len > 63) {
                return false;
            }
            has_dot = true;
            label_len = 0;
        } else if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-') {
            if (c == '-' && prev == '.') return false;
            ++label_len;
            if (label_len > 63) return false;
        } else {
            return false;
        }
        prev = c;
    }
    return has_dot && label_len >= 2;
}

static bool is_protected_from_external_feed(std::string_view candidate) noexcept {
    for (std::string_view prot : kProtectedDomains) {
        if (prot == candidate) return true;
        // Blocca anche eventuali antenati di un dominio protetto (es. "google.com" o "com")
        if (prot.size() > candidate.size()) {
            const size_t offset = prot.size() - candidate.size();
            if (prot[offset - 1] == '.' &&
                prot.substr(offset) == candidate) {
                return true;
            }
        }
    }
    return false;
}

static bool parse_feed_line(std::string_view raw_line, std::string& out_domain) {
    size_t start = 0;
    size_t end = raw_line.size();

    while (start < end && (raw_line[start] == ' ' || raw_line[start] == '\t' || raw_line[start] == '\r')) {
        ++start;
    }
    if (start >= end) return false;

    const char first = raw_line[start];
    if (first == '#' || first == '!' || first == ';' || first == '/') return false;

    // Tronca eventuali commenti inline
    const size_t comment = raw_line.find('#', start);
    if (comment != std::string_view::npos && comment < end) {
        end = comment;
    }
    while (end > start && (raw_line[end - 1] == ' ' || raw_line[end - 1] == '\t' || raw_line[end - 1] == '\r')) {
        --end;
    }
    if (start >= end) return false;

    std::string_view slice = raw_line.substr(start, end - start);

    // Supporto formato "domain-only" e formato "hosts" (0.0.0.0 / 127.0.0.1 / ::1)
    const size_t ws = slice.find_first_of(" \t");
    if (ws != std::string_view::npos) {
        const std::string_view first_tok = slice.substr(0, ws);
        if (first_tok != "0.0.0.0" && first_tok != "127.0.0.1" && first_tok != "::1") {
            return false;
        }
        const size_t dom_start = slice.find_first_not_of(" \t", ws);
        if (dom_start == std::string_view::npos) return false;
        const size_t dom_end = slice.find_first_of(" \t", dom_start);
        slice = (dom_end == std::string_view::npos)
                    ? slice.substr(dom_start)
                    : slice.substr(dom_start, dom_end - dom_start);
    }

    while (!slice.empty() && slice.back() == '.') {
        slice.remove_suffix(1);
    }
    if (slice.size() < 4 || slice.size() > 253) return false;

    out_domain.clear();
    out_domain.reserve(slice.size());
    for (char c : slice) {
        out_domain.push_back(ascii_lower_char(c));
    }

    if (!is_valid_domain_ascii(out_domain)) return false;
    if (is_protected_from_external_feed(out_domain)) return false;
    return true;
}

struct ParsedUrlParts {
    std::string host;
    std::string_view path_and_query;
};

static ParsedUrlParts extract_url_parts(std::string_view url) {
    ParsedUrlParts parts{};
    while (!url.empty() && (url.front() == ' ' || url.front() == '\t')) {
        url.remove_prefix(1);
    }
    if (url.empty()) return parts;

    size_t start = url.find("://");
    start = (start == std::string_view::npos) ? 0 : start + 3;

    // Include '\' come delimitatore di autorità (chiusura parser differential WHATWG)
    size_t end = url.find_first_of("/?#\\", start);
    if (end == std::string_view::npos) {
        end = url.size();
    } else {
        parts.path_and_query = url.substr(end);
    }

    // Gestione userinfo (user:pass@host)
    const size_t at_pos = url.find('@', start);
    if (at_pos != std::string_view::npos && at_pos < end) {
        start = at_pos + 1;
    }

    std::string_view authority = url.substr(start, end - start);
    if (authority.empty()) return parts;

    if (authority.front() == '[') {
        // IPv6 bracketed host (es. [::1]:8443 -> [::1])
        const size_t close_bracket = authority.find(']');
        if (close_bracket != std::string_view::npos) {
            authority = authority.substr(0, close_bracket + 1);
        }
    } else {
        const size_t colon = authority.rfind(':');
        if (colon != std::string_view::npos) {
            authority = authority.substr(0, colon);
        }
    }

    while (!authority.empty() && authority.back() == '.') {
        authority.remove_suffix(1);
    }

    parts.host = to_lower_ascii(authority);
    return parts;
}

static void populate_default_blocked(std::unordered_set<std::string>& target) {
    for (std::string_view d : kDefaultBlocked) {
        target.emplace(d);
    }
}

static void init_default_rules() {
    auto& st = state();
    if (st.initialized.load(std::memory_order_acquire)) return;

    std::unique_lock<std::shared_mutex> lock(st.list_mutex);
    if (st.initialized.load(std::memory_order_relaxed)) return;

    populate_default_blocked(st.blocked_domains);
    for (std::string_view p : kTrackingParams) {
        st.tracking_params.emplace(p);
    }

    st.initialized.store(true, std::memory_order_release);
}

static int load_feed_file_internal(const std::string& filepath, uint32_t max_entries) {
    init_default_rules();

    const uint32_t limit = (max_entries == 0)
                               ? kDefaultMaxFeedEntries
                               : std::min(max_entries, kHardMaxFeedEntries);

    std::ifstream file(filepath, std::ios::in | std::ios::binary);
    if (!file.is_open()) {
        return -1;
    }

    // Controllo Anti-OOM sulla dimensione file (rifiuta file anomali > 32 MB)
    file.seekg(0, std::ios::end);
    const std::streamoff file_bytes = file.tellg();
    if (file_bytes < 0 || file_bytes > kMaxFeedFileBytes) {
        return -2;
    }
    file.seekg(0, std::ios::beg);

    const size_t estimated_lines = (file_bytes > 0) ? static_cast<size_t>(file_bytes / 22) : 1024;
    const size_t reserve_count = std::min<size_t>(estimated_lines, limit) + 128;

    std::unordered_set<std::string> next_domains;
    next_domains.reserve(reserve_count);
    populate_default_blocked(next_domains);

    uint32_t loaded_from_feed = 0;
    char line_buf[kLineBufferBytes];
    std::string parsed_domain;

    // Lettura bounded su buffer stack fisso: immunità totale a file corrotti senza '\n'
    while (loaded_from_feed < limit) {
        file.getline(line_buf, static_cast<std::streamsize>(sizeof(line_buf)));
        const std::streamsize gcount = file.gcount();

        if (gcount == 0 && file.eof()) {
            break;
        }

        const bool truncated = file.fail() && !file.eof();
        if (truncated) {
            file.clear();
            file.ignore(std::numeric_limits<std::streamsize>::max(), '\n');
            // Accetta una riga troncata solo se il taglio cade dentro un commento '#'
            if (std::memchr(line_buf, '#', static_cast<size_t>(gcount)) == nullptr) {
                continue;
            }
        }

        if (parse_feed_line(std::string_view(line_buf), parsed_domain)) {
            if (next_domains.emplace(std::move(parsed_domain)).second) {
                ++loaded_from_feed;
            }
        }

        if (file.eof()) {
            break;
        }
    }

    // Swap atomico: merge di custom_domains DENTRO il write lock (elimina lost-update race).
    // La distruzione del vecchio set avviene FUORI dal lock quando next_domains esce dallo scope.
    {
        auto& st = state();
        std::unique_lock<std::shared_mutex> wlock(st.list_mutex);
        for (const auto& custom : st.custom_domains) {
            next_domains.insert(custom);
        }
        st.blocked_domains.swap(next_domains);
        st.threat_feed_rules.store(loaded_from_feed, std::memory_order_relaxed);
    }

    return static_cast<int>(loaded_from_feed);
}

static bool should_block_url_internal(std::string_view url) {
    init_default_rules();
    auto& st = state();
    st.total_inspected.fetch_add(1, std::memory_order_relaxed);

    const ParsedUrlParts parts = extract_url_parts(url);
    if (parts.host.empty()) return false;

    // 1. Ricerca gerarchica O(k) sui suffissi del dominio (sezione critica minimale)
    {
        std::shared_lock<std::shared_mutex> lock(st.list_mutex);
        size_t pos = 0;
        std::string candidate;
        while (true) {
            candidate.assign(parts.host, pos, std::string::npos);
            if (st.blocked_domains.find(candidate) != st.blocked_domains.end()) {
                st.blocked_requests.fetch_add(1, std::memory_order_relaxed);
                return true;
            }
            const size_t dot = parts.host.find('.', pos);
            if (dot == std::string::npos) break;
            pos = dot + 1;
        }
    }

    // 2. Blocco euristico beacon/pixel: zero allocazioni e FUORI dal lock
    if (!parts.path_and_query.empty()) {
        for (std::string_view pattern : kBeaconPatterns) {
            if (contains_ascii_icase(parts.path_and_query, pattern)) {
                st.blocked_requests.fetch_add(1, std::memory_order_relaxed);
                return true;
            }
        }
    }

    return false;
}

static std::string sanitize_url_internal(std::string_view url) {
    init_default_rules();
    const size_t q_pos = url.find('?');
    if (q_pos == std::string_view::npos) {
        return std::string(url);
    }

    const size_t hash_pos = url.find('#', q_pos);
    const std::string_view base = url.substr(0, q_pos);
    const std::string_view query = (hash_pos == std::string_view::npos)
                                       ? url.substr(q_pos + 1)
                                       : url.substr(q_pos + 1, hash_pos - q_pos - 1);
    const std::string_view fragment = (hash_pos == std::string_view::npos)
                                          ? std::string_view{}
                                          : url.substr(hash_pos);

    // tracking_params è immutabile dopo init_default_rules(): nessun lock necessario
    auto& st = state();
    std::string clean_query;
    clean_query.reserve(query.size());

    bool stripped = false;
    size_t start = 0;
    std::string key;

    while (start <= query.size()) {
        const size_t amp = query.find('&', start);
        const std::string_view pair = (amp == std::string_view::npos)
                                          ? query.substr(start)
                                          : query.substr(start, amp - start);

        if (!pair.empty()) {
            const size_t eq = pair.find('=');
            const std::string_view raw_key = (eq == std::string_view::npos) ? pair : pair.substr(0, eq);
            key.clear();
            key.reserve(raw_key.size());
            for (char c : raw_key) {
                key.push_back(ascii_lower_char(c));
            }

            if (st.tracking_params.find(key) != st.tracking_params.end()) {
                stripped = true;
            } else {
                if (!clean_query.empty()) clean_query.push_back('&');
                clean_query.append(pair.data(), pair.size());
            }
        }
        if (amp == std::string_view::npos) break;
        start = amp + 1;
    }

    if (stripped) {
        st.sanitized_urls.fetch_add(1, std::memory_order_relaxed);
    }

    std::string result;
    result.reserve(base.size() + clean_query.size() + fragment.size() + 1);
    result.append(base.data(), base.size());
    if (!clean_query.empty()) {
        result.push_back('?');
        result.append(clean_query);
    }
    result.append(fragment.data(), fragment.size());
    return result;
}

#ifdef __ANDROID__
// Guardia RAII per garantire ReleaseStringUTFChars anche in caso di eccezione
class JniUtfGuard {
public:
    JniUtfGuard(JNIEnv* env, jstring jstr) noexcept : env_(env), jstr_(jstr), chars_(nullptr) {
        if (env_ && jstr_) {
            chars_ = env_->GetStringUTFChars(jstr_, nullptr);
        }
    }
    ~JniUtfGuard() noexcept {
        if (env_ && jstr_ && chars_) {
            env_->ReleaseStringUTFChars(jstr_, chars_);
        }
    }
    JniUtfGuard(const JniUtfGuard&) = delete;
    JniUtfGuard& operator=(const JniUtfGuard&) = delete;

    const char* get() const noexcept { return chars_; }

private:
    JNIEnv* env_;
    jstring jstr_;
    const char* chars_;
};
#endif

}  // namespace strong

extern "C" {

struct StrongShieldStats {
    uint64_t total_inspected;
    uint64_t blocked_requests;
    uint64_t sanitized_urls;
    uint32_t active_rules;
    uint32_t threat_feed_rules;
};

int strong_shield_init(void) noexcept {
    try {
        strong::init_default_rules();
        return 0;
    } catch (...) {
        return -1;
    }
}

int strong_shield_add_domain(const char* domain) noexcept {
    if (!domain || domain[0] == '\0') return -1;
    try {
        strong::init_default_rules();
        std::string_view sv(domain);
        while (!sv.empty() && sv.back() == '.') {
            sv.remove_suffix(1);
        }
        std::string lower = strong::to_lower_ascii(sv);
        if (!strong::is_valid_domain_ascii(lower)) return -1;

        auto& st = strong::state();
        std::unique_lock<std::shared_mutex> lock(st.list_mutex);
        st.custom_domains.insert(lower);
        st.blocked_domains.insert(std::move(lower));
        return 0;
    } catch (...) {
        return -1;
    }
}

int strong_shield_load_file(const char* filepath, uint32_t max_entries) noexcept {
    if (!filepath || filepath[0] == '\0') return -1;
    try {
        return strong::load_feed_file_internal(filepath, max_entries);
    } catch (...) {
        return -1;
    }
}

int strong_shield_should_block(const char* url) noexcept {
    if (!url || url[0] == '\0') return 0;
    try {
        return strong::should_block_url_internal(url) ? 1 : 0;
    } catch (...) {
        return 0;
    }
}

int strong_shield_sanitize_url(const char* url, char* out_buf, int out_buf_size) noexcept {
    if (!url || !out_buf || out_buf_size <= 1) return -1;
    try {
        const size_t capacity = static_cast<size_t>(out_buf_size);
        std::string clean = strong::sanitize_url_internal(url);
        if (clean.size() >= capacity) {
            std::memcpy(out_buf, clean.data(), capacity - 1);
            out_buf[capacity - 1] = '\0';
            return -2;
        }
        std::memcpy(out_buf, clean.data(), clean.size() + 1);
        return 0;
    } catch (...) {
        out_buf[0] = '\0';
        return -1;
    }
}

void strong_shield_get_stats(StrongShieldStats* out) noexcept {
    if (!out) return;
    try {
        strong::init_default_rules();
        auto& st = strong::state();
        out->total_inspected = st.total_inspected.load(std::memory_order_relaxed);
        out->blocked_requests = st.blocked_requests.load(std::memory_order_relaxed);
        out->sanitized_urls = st.sanitized_urls.load(std::memory_order_relaxed);
        out->threat_feed_rules = st.threat_feed_rules.load(std::memory_order_relaxed);
        std::shared_lock<std::shared_mutex> lock(st.list_mutex);
        out->active_rules = static_cast<uint32_t>(st.blocked_domains.size());
    } catch (...) {
        std::memset(out, 0, sizeof(StrongShieldStats));
    }
}

void strong_shield_reset_stats(void) noexcept {
    auto& st = strong::state();
    st.total_inspected.store(0, std::memory_order_relaxed);
    st.blocked_requests.store(0, std::memory_order_relaxed);
    st.sanitized_urls.store(0, std::memory_order_relaxed);
}

#ifdef __ANDROID__

JNIEXPORT void JNICALL
Java_org_sbrwge_strongbrowser_StrongBrowserEngine_nativeInit(JNIEnv* env, jclass clazz) noexcept {
    (void)env;
    (void)clazz;
    strong_shield_init();
}

JNIEXPORT jboolean JNICALL
Java_org_sbrwge_strongbrowser_StrongBrowserEngine_nativeShouldBlock(
    JNIEnv* env, jclass clazz, jstring j_url) noexcept {
    (void)clazz;
    if (!env || !j_url) return JNI_FALSE;
    try {
        strong::JniUtfGuard guard(env, j_url);
        if (!guard.get()) return JNI_FALSE;
        return strong::should_block_url_internal(guard.get()) ? JNI_TRUE : JNI_FALSE;
    } catch (...) {
        return JNI_FALSE;
    }
}

JNIEXPORT jstring JNICALL
Java_org_sbrwge_strongbrowser_StrongBrowserEngine_nativeSanitizeUrl(
    JNIEnv* env, jclass clazz, jstring j_url) noexcept {
    (void)clazz;
    if (!env) return nullptr;
    if (!j_url) return env->NewStringUTF("");
    try {
        strong::JniUtfGuard guard(env, j_url);
        if (!guard.get()) return env->NewStringUTF("");
        std::string clean = strong::sanitize_url_internal(guard.get());
        if (env->ExceptionCheck()) return nullptr;
        return env->NewStringUTF(clean.c_str());
    } catch (...) {
        return j_url;
    }
}

#endif  // __ANDROID__

}  // extern "C"
