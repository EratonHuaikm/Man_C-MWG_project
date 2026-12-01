#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Modulo: STRONG-Browser v1.1.1 (IP-Only Shield + Real-Time Threat Intelligence)
Architettura: Kivy Cyber-Green Control Bar + Hardened Android WebView + C++17 Lock-Free Core

[FREE WORLD & DISCLAIMER]
AI-KM / SBRW-GE STRONG-Browser è un progetto Free World (GNU GPLv3).
Chiunque può sviluppare o migliorare il sistema/programma. Lo sviluppatore
e il progetto AI-KM non sono responsabili per eventuali malfunzionamenti
o danni diretti/indiretti a persone, dispositivi o proprietà.
"""

import os
import re
import ssl
import sys
import hmac
import json
import time
import ctypes
import hashlib
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple


# =====================================================================
# 0. COSTANTI DI CONFIGURAZIONE, SICUREZZA E THREAT INTELLIGENCE
# =====================================================================

HOME_URL = "https://www.google.com"
TOP_BAR_DP = 102
BOTTOM_BAR_DP = 36

# Limiti Anti-DoS & TTL per aggiornamento Threat Intelligence
THREAT_FEED_TTL_SECONDS = 12 * 3600         # 12 ore
MAX_FEED_DOWNLOAD_BYTES = 10 * 1024 * 1024  # Max 10 MB per singolo feed
MAX_THREAT_ENTRIES = 250_000                # Cap RAM su Android
FEED_TIMEOUT_SECONDS = 12.0
MAX_FEED_REDIRECTS = 3

# Feed Open-Source Key-Free (Anti-Malware, Anti-Phishing, Anti-Botnet C2)
THREAT_FEEDS: Dict[str, List[str]] = {
    "hagezi_tif_mini": [
        "https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/domains/tif.mini.txt",
        "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/domains/tif.mini.txt",
    ],
    "phishing_army": [
        "https://phishing.army/download/phishing_army_blocklist.txt",
    ],
}

# Endpoint opzionale Abuse.ch URLhaus (attivo solo con Auth-Key personale dell'utente)
ABUSECH_URLHAUS_HOSTFILE = "https://urlhaus.abuse.ch/downloads/hostfile/"

_BLOCKED_SCHEMES = frozenset({
    "javascript", "file", "data", "vbscript", "intent", "content",
    "blob", "about", "chrome", "ftp", "tel", "mailto", "view-source",
    "filesystem", "market", "sms", "smsto", "geo",
})
_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")
_HOST_PORT_RE = re.compile(r"^([a-zA-Z0-9.-]+):(\d{1,5})(?:[/?#].*)?$")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_DOMAIN_LABEL_RE = re.compile(
    r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]{2,63}$"
)

_FALLBACK_TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid",
    "yclid", "mc_cid", "mc_eid", "igshid", "si", "ved", "ei", "gs_lcrp",
    "oq", "sxsrf", "sca_esv", "_ga", "_gl",
})


# =====================================================================
# 1. BRIDGE NATIVO C++17 (CTYPES LOCK-FREE TELEMETRY & BULK LOADER)
# =====================================================================

class _StrongShieldStats(ctypes.Structure):
    _fields_ = [
        ("total_inspected", ctypes.c_uint64),
        ("blocked_requests", ctypes.c_uint64),
        ("sanitized_urls", ctypes.c_uint64),
        ("active_rules", ctypes.c_uint32),
        ("threat_feed_rules", ctypes.c_uint32),
    ]


@dataclass(frozen=True)
class ShieldTelemetry:
    native_active: bool
    total_inspected: int
    blocked_requests: int
    sanitized_urls: int
    active_rules: int
    threat_feed_rules: int


def _sanitize_url_python_fallback(url: str) -> str:
    """Fallback puro Python per rimozione parametri spia quando libstrong_shield.so non è caricata."""
    q_pos = url.find("?")
    if q_pos == -1:
        return url

    hash_pos = url.find("#", q_pos)
    base = url[:q_pos]
    query = url[q_pos + 1:] if hash_pos == -1 else url[q_pos + 1:hash_pos]
    fragment = "" if hash_pos == -1 else url[hash_pos:]

    clean_pairs = []
    for pair in query.split("&"):
        if not pair:
            continue
        key = pair.split("=", 1)[0].lower()
        if key not in _FALLBACK_TRACKING_PARAMS:
            clean_pairs.append(pair)

    if not clean_pairs:
        return base + fragment
    return f"{base}?{'&'.join(clean_pairs)}{fragment}"


def _format_compact_count(value: int) -> str:
    """Formatta contatori elevati (es. 174200 -> 174.2k) per mantenere la barra su singola riga."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.1f}k"
    return str(value)


class StrongNativeBridge:
    """
    Carica libstrong_shield.so nel rispetto di SELinux (Android nativeLibraryDir)
    con fallback su libstrong_shield_host.so per validazione Linux/Colab.
    """

    def __init__(self) -> None:
        self.lib: Optional[ctypes.CDLL] = None
        self._load()

    def _bind(self, lib: ctypes.CDLL) -> None:
        lib.strong_shield_init.argtypes = []
        lib.strong_shield_init.restype = ctypes.c_int

        lib.strong_shield_add_domain.argtypes = [ctypes.c_char_p]
        lib.strong_shield_add_domain.restype = ctypes.c_int

        lib.strong_shield_load_file.argtypes = [ctypes.c_char_p, ctypes.c_uint32]
        lib.strong_shield_load_file.restype = ctypes.c_int

        lib.strong_shield_should_block.argtypes = [ctypes.c_char_p]
        lib.strong_shield_should_block.restype = ctypes.c_int

        lib.strong_shield_sanitize_url.argtypes = [
            ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int
        ]
        lib.strong_shield_sanitize_url.restype = ctypes.c_int

        lib.strong_shield_get_stats.argtypes = [ctypes.POINTER(_StrongShieldStats)]
        lib.strong_shield_get_stats.restype = None

        lib.strong_shield_reset_stats.argtypes = []
        lib.strong_shield_reset_stats.restype = None

    def _load(self) -> None:
        base = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            "libstrong_shield.so",
            os.path.join(base, "libstrong_shield.so"),
            os.path.join(base, "libstrong_shield_host.so"),
            os.path.join(os.getcwd(), "libstrong_shield_host.so"),
        ]
        for path in candidates:
            try:
                lib = ctypes.CDLL(path)
                self._bind(lib)
                lib.strong_shield_init()
                self.lib = lib
                return
            except (OSError, AttributeError):
                continue

    @property
    def is_available(self) -> bool:
        return self.lib is not None

    def load_feed_file(self, filepath: str, max_entries: int = MAX_THREAT_ENTRIES) -> int:
        if not self.lib or not filepath or not os.path.isfile(filepath):
            return -1
        encoded = filepath.encode("utf-8", errors="ignore")
        return int(self.lib.strong_shield_load_file(encoded, ctypes.c_uint32(max_entries)))

    def should_block(self, url: str) -> bool:
        if not self.lib or not url:
            return False
        clean_in = _CTRL_CHARS_RE.sub("", url)
        if not clean_in:
            return False
        encoded = clean_in.encode("utf-8", errors="ignore")
        return bool(self.lib.strong_shield_should_block(encoded))

    def sanitize_url(self, url: str) -> str:
        if not url:
            return url
        clean_in = _CTRL_CHARS_RE.sub("", url)
        if not self.lib:
            return _sanitize_url_python_fallback(clean_in)

        encoded = clean_in.encode("utf-8", errors="ignore")
        buf_size = max(1024, len(encoded) + 128)
        out_buf = ctypes.create_string_buffer(buf_size)
        rc = self.lib.strong_shield_sanitize_url(encoded, out_buf, buf_size)
        if rc == 0:
            return out_buf.value.decode("utf-8", errors="ignore")
        return _sanitize_url_python_fallback(clean_in)

    def add_blocked_domain(self, domain: str) -> bool:
        if not self.lib or not domain:
            return False
        cleaned = _CTRL_CHARS_RE.sub("", domain).strip().lower()
        if not cleaned or " " in cleaned:
            return False
        return self.lib.strong_shield_add_domain(cleaned.encode("utf-8", errors="ignore")) == 0

    def get_telemetry(self) -> ShieldTelemetry:
        if not self.lib:
            return ShieldTelemetry(False, 0, 0, 0, 0, 0)
        raw = _StrongShieldStats()
        self.lib.strong_shield_get_stats(ctypes.byref(raw))
        return ShieldTelemetry(
            native_active=True,
            total_inspected=int(raw.total_inspected),
            blocked_requests=int(raw.blocked_requests),
            sanitized_urls=int(raw.sanitized_urls),
            active_rules=int(raw.active_rules),
            threat_feed_rules=int(raw.threat_feed_rules),
        )

    def reset_stats(self) -> None:
        if self.lib:
            self.lib.strong_shield_reset_stats()


SHIELD = StrongNativeBridge()


# =====================================================================
# 2. MODULO THREAT INTELLIGENCE (ANTI-MALWARE / PHISHING / BOTNET C2)
# =====================================================================

class _HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Impedisce downgrade HTTPS -> HTTP e redirect SSRF (file://, ftp://) sui feed."""

    max_redirections = MAX_FEED_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl or not newurl.lower().startswith("https://"):
            raise urllib.error.URLError("Redirect verso schema non HTTPS bloccato")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ThreatIntelManager:
    """
    Scarica, valida, deduplica e salva atomicamente le liste Threat Intelligence
    nello storage privato dell'app (user_data_dir) con verifica SHA-256,
    TLS >= 1.2 (certifi), TTL 12h e hot-reload C++17.
    """

    def __init__(
        self,
        storage_dir: str,
        bridge: StrongNativeBridge = SHIELD,
        ttl_seconds: int = THREAT_FEED_TTL_SECONDS,
        max_entries: int = MAX_THREAT_ENTRIES,
    ) -> None:
        self.storage_dir = Path(storage_dir)
        self.cache_file = self.storage_dir / "threat_intel.txt"
        self.meta_file = self.storage_dir / "threat_intel_meta.json"
        self.bridge = bridge
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries

        self._stop_event = threading.Event()
        self._sync_thread: Optional[threading.Thread] = None
        self._state_lock = threading.Lock()
        self._status = "IDLE"
        self._ssl_ctx = self._build_ssl_context()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=self._ssl_ctx),
            _HttpsOnlyRedirectHandler(),
        )

    @staticmethod
    def _build_ssl_context() -> ssl.SSLContext:
        """
        Costruisce un SSLContext TLS >= 1.2 compatibile con OpenSSL Android (p4a).
        Usa il bundle Root CA autonomo di certifi con fallback al trust store di sistema.
        """
        ctx: Optional[ssl.SSLContext] = None
        try:
            import certifi
            ca_bundle = certifi.where()
            if ca_bundle and os.path.isfile(ca_bundle):
                ctx = ssl.create_default_context(cafile=ca_bundle)
        except (ImportError, OSError, ssl.SSLError):
            ctx = None

        if ctx is None:
            ctx = ssl.create_default_context()

        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        if hasattr(ssl, "TLSVersion"):
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        return ctx

    @property
    def status(self) -> str:
        with self._state_lock:
            return self._status

    def _set_status(self, value: str) -> None:
        with self._state_lock:
            self._status = value

    @staticmethod
    def parse_domain_line(raw_line: str) -> Optional[str]:
        """Estrae e valida un dominio da righe plain-domain o formato hosts (0.0.0.0 / 127.0.0.1)."""
        line = raw_line.strip()
        if not line or line[0] in ("#", "!", ";", "/"):
            return None
        if "#" in line:
            line = line.split("#", 1)[0].strip()
        if not line:
            return None

        parts = line.split()
        if len(parts) == 1:
            candidate = parts[0]
        elif len(parts) >= 2 and parts[0] in ("0.0.0.0", "127.0.0.1", "::1"):
            candidate = parts[1]
        else:
            return None

        candidate = candidate.rstrip(".").lower()
        if _DOMAIN_LABEL_RE.match(candidate):
            return candidate
        return None

    def parse_feed_text(self, text: str, target_set: Set[str]) -> int:
        added = 0
        for line in text.splitlines():
            if len(target_set) >= self.max_entries:
                break
            domain = self.parse_domain_line(line)
            if domain and domain not in target_set:
                target_set.add(domain)
                added += 1
        return added

    def _read_metadata(self) -> Dict:
        if not self.meta_file.is_file():
            return {}
        try:
            data = json.loads(self.meta_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def verify_cache_integrity(self) -> bool:
        """Verifica in streaming che threat_intel.txt corrisponda allo SHA-256 salvato nei metadati."""
        if not self.cache_file.is_file() or self.cache_file.stat().st_size == 0:
            return False
        meta = self._read_metadata()
        expected = meta.get("sha256")
        if not isinstance(expected, str) or len(expected) != 64:
            return False

        hasher = hashlib.sha256()
        try:
            with open(self.cache_file, "rb") as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    hasher.update(chunk)
        except OSError:
            return False

        return hmac.compare_digest(hasher.hexdigest(), expected.lower())

    def is_cache_fresh(self, now_ts: Optional[float] = None) -> bool:
        if not self.verify_cache_integrity():
            return False
        meta = self._read_metadata()
        try:
            updated_utc = float(meta.get("updated_utc", 0.0) or 0.0)
        except (TypeError, ValueError):
            return False
        if updated_utc <= 0.0:
            return False

        current = time.time() if now_ts is None else now_ts
        age = current - updated_utc
        # Protezione anche contro salti indietro dell'orologio di sistema (clock skew)
        return 0.0 <= age < self.ttl_seconds

    def save_domains_atomically(
        self, domains: Set[str], sources: List[str], now_ts: Optional[float] = None
    ) -> Tuple[int, str]:
        """Scrittura atomica su storage interno (.tmp -> fsync -> os.replace) con cleanup errori."""
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        sorted_domains = sorted(domains)[: self.max_entries]
        payload = ("\n".join(sorted_domains) + "\n").encode("utf-8")
        digest = hashlib.sha256(payload).hexdigest()

        tmp_cache = self.storage_dir / "threat_intel.txt.tmp"
        tmp_meta = self.storage_dir / "threat_intel_meta.json.tmp"

        try:
            with open(tmp_cache, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_cache, self.cache_file)

            meta = {
                "updated_utc": round(time.time() if now_ts is None else now_ts, 2),
                "entries": len(sorted_domains),
                "sha256": digest,
                "sources": sources,
            }
            with open(tmp_meta, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_meta, self.meta_file)
        except OSError:
            for orphan in (tmp_cache, tmp_meta):
                try:
                    if orphan.exists():
                        orphan.unlink()
                except OSError:
                    pass
            raise

        return len(sorted_domains), digest

    def _download_feed_capped(
        self, url: str, extra_headers: Optional[Dict[str, str]] = None
    ) -> Optional[str]:
        if not url.lower().startswith("https://"):
            return None

        headers = {
            "User-Agent": "STRONG-Browser-ThreatShield/1.1 (+GNU-GPLv3)",
            "Accept": "text/plain,*/*",
        }
        if extra_headers:
            headers.update(extra_headers)

        req = urllib.request.Request(url, headers=headers)
        chunks: List[bytes] = []
        total_bytes = 0

        try:
            with self._opener.open(req, timeout=FEED_TIMEOUT_SECONDS) as resp:
                if getattr(resp, "status", 200) != 200:
                    return None
                final_url = resp.geturl() or ""
                if not final_url.lower().startswith("https://"):
                    return None

                while not self._stop_event.is_set():
                    buf = resp.read(65536)
                    if not buf:
                        break
                    total_bytes += len(buf)
                    if total_bytes > MAX_FEED_DOWNLOAD_BYTES:
                        return None  # Protezione Anti-DoS
                    chunks.append(buf)
            if self._stop_event.is_set():
                return None
            return b"".join(chunks).decode("utf-8", errors="ignore")
        except (urllib.error.URLError, OSError, ssl.SSLError, TimeoutError):
            return None

    def _get_optional_abusech_key(self) -> Optional[str]:
        env_key = os.environ.get("STRONG_ABUSECH_AUTH_KEY", "").strip()
        if env_key:
            return env_key
        key_file = self.storage_dir / "abusech_auth_key.txt"
        if key_file.is_file():
            try:
                content = key_file.read_text(encoding="utf-8").strip()
                if content:
                    return content
            except OSError:
                pass
        return None

    def load_cached_into_core(self) -> int:
        if not self.cache_file.is_file():
            return 0
        if not self.verify_cache_integrity():
            return -2  # Cache corrotta o alterata: rifiutata dal caricamento nativo
        if not self.bridge.is_available:
            self._set_status("SAFE")
            return -1
        loaded = self.bridge.load_feed_file(str(self.cache_file), self.max_entries)
        if loaded >= 0:
            self._set_status("READY")
        return loaded

    def sync_now(self, force: bool = False) -> int:
        """Carica la cache verificata e aggiorna da rete solo se mancante, corrotta o scaduta."""
        loaded = self.load_cached_into_core()
        if not force and self.is_cache_fresh():
            self._set_status("READY" if self.bridge.is_available else "SAFE")
            return loaded

        self._set_status("SYNC")
        collected: Set[str] = set()
        active_sources: List[str] = []

        # 1. Feed Open-Source Key-Free (HaGeZi TIF Mini + Phishing Army)
        for name, urls in THREAT_FEEDS.items():
            if self._stop_event.is_set() or len(collected) >= self.max_entries:
                break
            for url in urls:
                text = self._download_feed_capped(url)
                if text:
                    if self.parse_feed_text(text, collected) > 0:
                        active_sources.append(name)
                    break

        # 2. Abuse.ch URLhaus opzionale (solo con Auth-Key personale utente)
        abuse_key = self._get_optional_abusech_key()
        if abuse_key and not self._stop_event.is_set() and len(collected) < self.max_entries:
            text = self._download_feed_capped(
                ABUSECH_URLHAUS_HOSTFILE, extra_headers={"Auth-Key": abuse_key}
            )
            if text and self.parse_feed_text(text, collected) > 0:
                active_sources.append("abusech_urlhaus")

        if self._stop_event.is_set():
            return loaded

        if collected:
            try:
                self.save_domains_atomically(collected, active_sources)
                reloaded = self.load_cached_into_core()
                if reloaded >= 0:
                    self._set_status("READY")
                else:
                    self._set_status("SAFE" if not self.bridge.is_available else "CACHE")
                return reloaded
            except OSError:
                self._set_status("CACHE" if loaded > 0 else "OFFLINE")
                return loaded

        self._set_status("CACHE" if loaded > 0 else "OFFLINE")
        return loaded

    def start_async_sync(self, force: bool = False) -> None:
        with self._state_lock:
            if self._sync_thread is not None and self._sync_thread.is_alive():
                return
            self._stop_event.clear()
            self._sync_thread = threading.Thread(
                target=self.sync_now,
                kwargs={"force": force},
                daemon=True,
                name="StrongThreatSync",
            )
            self._sync_thread.start()

    def stop(self) -> None:
        self._stop_event.set()


# =====================================================================
# 3. NORMALIZZAZIONE SICURA INPUT BARRA INDIRIZZI (ALLOWLIST STRETTA)
# =====================================================================

def normalize_user_input(raw_input: str) -> str:
    """
    Normalizza in sicurezza l'input della barra indirizzi (allineato 1:1 con Java):
    - Rimuove caratteri di controllo (\x00, \r, \n)
    - Esegue upgrade case-insensitive HTTP -> HTTPS e ripulisce slash malformati
    - Riconosce domini validi con porta (es. example.com:8443/path)
    - Blocca schemi non-web pericolosi o arbitrari (javascript:, file:, market://, view-source:)
    - Instrada query testuali su Google Search pulito e sanitizza i parametri spia
    """
    if not raw_input:
        return HOME_URL

    text = _CTRL_CHARS_RE.sub("", raw_input).strip()
    if not text:
        return HOME_URL

    lower_text = text.lower()

    # 1. Schemi web espliciti con // (upgrade forzato a HTTPS)
    if lower_text.startswith("https://"):
        rest = text[8:].lstrip("/")
        url = f"https://{rest}" if rest else HOME_URL
        return SHIELD.sanitize_url(url)

    if lower_text.startswith("http://"):
        rest = text[7:].lstrip("/")
        url = f"https://{rest}" if rest else HOME_URL
        return SHIELD.sanitize_url(url)

    # 2. Distinzione host:porta valido (es. example.com:8443/api) prima del check schemi
    if " " not in text:
        hp_match = _HOST_PORT_RE.match(text)
        if hp_match:
            host_part, port_str = hp_match.group(1), hp_match.group(2)
            port_num = int(port_str)
            if (
                "." in host_part
                and not host_part.startswith(".")
                and not host_part.endswith(".")
                and ".." not in host_part
                and 1 <= port_num <= 65535
            ):
                return SHIELD.sanitize_url(f"https://{text}")

    # 3. Allowlist schemi: blocca schemi pericolosi, URI con '://' e schemi compatti non-web
    scheme_match = _SCHEME_RE.match(text)
    if scheme_match:
        scheme = scheme_match.group(1).lower()
        rest = text[scheme_match.end():]
        if scheme in ("http", "https"):
            cleaned_rest = rest.lstrip("/")
            if not cleaned_rest or " " in cleaned_rest:
                return HOME_URL
            return SHIELD.sanitize_url(f"https://{cleaned_rest}")

        if scheme in _BLOCKED_SCHEMES or rest.startswith("//") or (" " not in text and "." not in scheme):
            return HOME_URL

    # 4. Dominio diretto vs query di ricerca Google pulita
    host_candidate = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if (
        "." in host_candidate
        and " " not in text
        and not host_candidate.startswith(".")
        and not host_candidate.endswith(".")
        and ".." not in host_candidate
    ):
        url = f"https://{text}"
    else:
        url = f"{HOME_URL}/search?q={urllib.parse.quote_plus(text)}"

    return SHIELD.sanitize_url(url)


# =====================================================================
# 4. INTERFACCIA KIVY CYBER-GREEN + ANDROID WEBVIEW ORCHESTRATOR
# =====================================================================

KV_STRONG_UI = """
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp

<StrongShell>:
    orientation: 'vertical'
    canvas.before:
        Color:
            rgba: 0.015, 0.06, 0.06, 1.0
        Rectangle:
            pos: self.pos
            size: self.size

    # --- TOP BAR: CONTROLLI & BARRA INDIRIZZI ---
    BoxLayout:
        id: top_bar
        orientation: 'vertical'
        size_hint_y: None
        height: dp(root.top_bar_dp)
        padding: [dp(8), dp(6)]
        spacing: dp(6)
        canvas.before:
            Color:
                rgba: 0.04, 0.09, 0.11, 1.0
            Rectangle:
                pos: self.pos
                size: self.size
            Color:
                rgba: 0.0, 0.95, 0.55, 0.5
            Line:
                points: [self.x, self.y, self.right, self.y]
                width: dp(1.2)

        # Riga 1: Stato Shield + Panic Wipe
        BoxLayout:
            size_hint_y: None
            height: dp(34)
            spacing: dp(6)

            Label:
                text: root.shield_banner
                font_size: sp(10.5)
                bold: True
                color: 0.0, 1.0, 0.55, 1.0
                halign: 'left'
                valign: 'middle'
                text_size: self.size
                shorten: True
                shorten_from: 'right'

            Button:
                text: "PANIC WIPE"
                size_hint_x: None
                width: dp(88)
                font_size: sp(10)
                bold: True
                background_normal: ''
                background_color: 0.85, 0.14, 0.24, 1.0
                color: 1.0, 1.0, 1.0, 1.0
                on_release: root.trigger_panic_wipe()

        # Riga 2: Indietro, Input URL/Ricerca, Vai, Ricarica
        BoxLayout:
            size_hint_y: None
            height: dp(46)
            spacing: dp(6)

            Button:
                text: "<"
                size_hint_x: None
                width: dp(38)
                bold: True
                background_normal: ''
                background_color: 0.88, 0.38, 0.20, 1.0
                color: 0.0, 1.0, 0.55, 1.0
                on_release: root.nav_back()

            TextInput:
                id: url_input
                text: "https://www.google.com"
                multiline: False
                font_size: sp(12.5)
                background_color: 0.02, 0.05, 0.07, 1.0
                foreground_color: 0.92, 0.98, 0.96, 1.0
                cursor_color: 0.0, 1.0, 0.55, 1.0
                padding: [dp(10), dp(11)]
                on_text_validate: root.navigate(self.text)

            Button:
                text: "VAI"
                size_hint_x: None
                width: dp(48)
                bold: True
                font_size: sp(11)
                background_normal: ''
                background_color: 0.3, 0.72, 0.42, 1.0
                color: 0.02, 0.05, 0.05, 1.0
                on_release: root.navigate(url_input.text)

            Button:
                text: "R"
                size_hint_x: None
                width: dp(34)
                bold: True
                background_normal: ''
                background_color: 0.58, 0.28, 0.30, 1.0
                color: 0.0, 1.0, 0.55, 1.0
                on_release: root.nav_reload()

    # --- VIEWPORT RISERVATO ALLA WEBVIEW NATIVA ANDROID ---
    Widget:
        id: viewport_placeholder

    # --- BOTTOM TELEMETRY BAR ---
    BoxLayout:
        id: bottom_bar
        size_hint_y: None
        height: dp(root.bottom_bar_dp)
        padding: [dp(10), dp(4)]
        canvas.before:
            Color:
                rgba: 0.03, 0.07, 0.09, 1.0
            Rectangle:
                pos: self.pos
                size: self.size
            Color:
                rgba: 0.0, 0.95, 0.55, 0.35
            Line:
                points: [self.x, self.top, self.right, self.top]
                width: dp(1.0)

        Label:
            text: root.telemetry_footer
            font_size: sp(9.5)
            color: 0.65, 0.92, 0.30, 1.0
            halign: 'left'
            valign: 'middle'
            text_size: self.size
            shorten: True
            shorten_from: 'right'
"""


def launch_strong_browser() -> None:
    from kivy.app import App
    from kivy.clock import Clock
    from kivy.core.window import Window
    from kivy.lang import Builder
    from kivy.metrics import dp
    from kivy.properties import NumericProperty, StringProperty
    from kivy.uix.boxlayout import BoxLayout
    from kivy.utils import platform

    Builder.load_string(KV_STRONG_UI)

    class StrongShell(BoxLayout):
        top_bar_dp = NumericProperty(TOP_BAR_DP)
        bottom_bar_dp = NumericProperty(BOTTOM_BAR_DP)
        shield_banner = StringProperty("STRONG-BROWSER • IP SHIELD [ON]")
        telemetry_footer = StringProperty("Avvio C++17 Shield + Threat Intel...")

        def __init__(self, storage_dir: str, **kwargs):
            super().__init__(**kwargs)
            self.android_engine = None
            self._wipe_banner_event = None
            self._telemetry_event = None
            self._wipe_guard_until = 0.0
            self._kb_bound = False
            self.threat_intel = ThreatIntelManager(storage_dir=storage_dir, bridge=SHIELD)

            self._init_android_engine()
            self.threat_intel.start_async_sync(force=False)
            self._telemetry_event = Clock.schedule_interval(self._refresh_telemetry, 0.75)

            Window.bind(on_resize=self._on_layout_change)
            Window.bind(on_keyboard=self._on_keyboard)
            if hasattr(Window, "keyboard_height"):
                Window.bind(keyboard_height=self._on_layout_change)
                self._kb_bound = True

        def _compute_margins(self) -> Tuple[int, int]:
            kb_height = int(getattr(Window, "keyboard_height", 0) or 0)
            top_px = int(round(dp(self.top_bar_dp)))
            bottom_px = max(int(round(dp(self.bottom_bar_dp))), kb_height)
            return top_px, bottom_px

        def _safe_jni_call(self, method_name: str, *args):
            if self.android_engine is None:
                return None
            try:
                fn = getattr(self.android_engine, method_name)
                return fn(*args)
            except Exception:
                return None

        def _init_android_engine(self) -> None:
            if platform != "android":
                self.telemetry_footer = "Desktop Preview (WebView attiva su Android APK)"
                return
            try:
                from jnius import autoclass
                PythonActivity = autoclass("org.kivy.android.PythonActivity")
                StrongBrowserEngine = autoclass("org.sbrwge.strongbrowser.StrongBrowserEngine")
                self.android_engine = StrongBrowserEngine(PythonActivity.mActivity)
                top_px, bottom_px = self._compute_margins()
                self.android_engine.attach(top_px, bottom_px, HOME_URL)
            except Exception as exc:
                self.android_engine = None
                self.telemetry_footer = f"SAFE-MODE (Engine Android: {type(exc).__name__})"

        def _on_layout_change(self, *_args) -> None:
            top_px, bottom_px = self._compute_margins()
            self._safe_jni_call("updateMargins", top_px, bottom_px)

        def _on_keyboard(self, _window, key: int, *_args) -> bool:
            if key == 27:
                # Se si sta digitando nella barra indirizzi, il tasto Back chiude solo la tastiera
                if self.ids.url_input.focus:
                    self.ids.url_input.focus = False
                    return True
                if self.android_engine is not None:
                    self.nav_back()
                    return True
            return False

        def _refresh_telemetry(self, _dt: float) -> None:
            t = SHIELD.get_telemetry()
            mode = "C++17" if t.native_active else "SAFE"
            ti_state = self.threat_intel.status
            if ti_state == "SYNC":
                ti_label = "SYNC"
            elif ti_state in ("OFFLINE", "SAFE") and t.active_rules == 0:
                ti_label = ti_state
            else:
                ti_label = _format_compact_count(t.active_rules)

            self.telemetry_footer = (
                f"[{mode}] BLK: {_format_compact_count(t.blocked_requests)} | "
                f"REQ: {_format_compact_count(t.total_inspected)} | "
                f"URL: {_format_compact_count(t.sanitized_urls)} | TI: {ti_label}"
            )
            if (
                self.android_engine is not None
                and not self.ids.url_input.focus
                and time.monotonic() >= self._wipe_guard_until
            ):
                live_url = self._safe_jni_call("getCurrentUrl")
                if isinstance(live_url, str) and live_url and live_url != self.ids.url_input.text:
                    self.ids.url_input.text = live_url

        def navigate(self, raw_text: str) -> None:
            target = normalize_user_input(raw_text)
            self.ids.url_input.focus = False
            self.ids.url_input.text = target
            self._safe_jni_call("loadCleanUrl", target)

        def nav_back(self) -> None:
            self._safe_jni_call("goBack")

        def nav_reload(self) -> None:
            self._safe_jni_call("reload")

        def trigger_panic_wipe(self) -> None:
            # Distrugge tracce utente e contatori, preservando le liste difensive Threat Intel
            SHIELD.reset_stats()
            self.ids.url_input.focus = False
            self._wipe_guard_until = time.monotonic() + 2.0
            self._safe_jni_call("panicWipe", HOME_URL)
            self.ids.url_input.text = HOME_URL
            self.shield_banner = "PANIC WIPE OK • SESSIONE AZZERATA"

            if self._wipe_banner_event is not None:
                self._wipe_banner_event.cancel()
            self._wipe_banner_event = Clock.schedule_once(
                lambda _dt: setattr(
                    self, "shield_banner", "STRONG-BROWSER • IP SHIELD [ON]"
                ),
                2.5,
            )

        def shutdown(self) -> None:
            self.threat_intel.stop()
            try:
                Window.unbind(on_resize=self._on_layout_change)
                Window.unbind(on_keyboard=self._on_keyboard)
                if self._kb_bound:
                    Window.unbind(keyboard_height=self._on_layout_change)
                    self._kb_bound = False
            except Exception:
                pass

            if self._telemetry_event is not None:
                self._telemetry_event.cancel()
                self._telemetry_event = None
            if self._wipe_banner_event is not None:
                self._wipe_banner_event.cancel()
                self._wipe_banner_event = None
            self._safe_jni_call("panicWipe", "")

    class StrongBrowserApp(App):
        def build(self):
            self.title = "STRONG-Browser v1.1.1"
            self.shell = StrongShell(storage_dir=self.user_data_dir)
            return self.shell

        def on_pause(self):
            return True

        def on_resume(self):
            if hasattr(self, "shell"):
                self.shell._on_layout_change()
                # Verifica TTL 12h al rientro da background prolungato
                self.shell.threat_intel.start_async_sync(force=False)

        def on_stop(self):
            if hasattr(self, "shell"):
                self.shell.shutdown()

    StrongBrowserApp().run()


# =====================================================================
# 5. SUITE DI VALIDAZIONE COMPLETA (SICUREZZA + TLS + SHA-256 + C++17)
# =====================================================================

def run_verification_suite() -> None:
    # --- FASE A: Hardening URL (Allowlist), TLS certifi, Redirect & Integrità Cache ---
    assert normalize_user_input("") == HOME_URL
    assert normalize_user_input("   ") == HOME_URL
    assert normalize_user_input("http://openai.com") == "https://openai.com"
    assert normalize_user_input("HTTP://Example.COM/path") == "https://Example.COM/path"
    assert normalize_user_input("http:example.com") == "https://example.com"
    assert normalize_user_input("https:///example.com/ok") == "https://example.com/ok"
    assert normalize_user_input("example.com:8443/api") == "https://example.com:8443/api"

    # Blocco schemi pericolosi e sconosciuti (Allowlist stretta)
    assert normalize_user_input("javascript:alert(document.domain)") == HOME_URL
    assert normalize_user_input("javascript: alert(1)") == HOME_URL
    assert normalize_user_input("file:///etc/passwd.txt") == HOME_URL
    assert normalize_user_input("market://details?id=com.evil") == HOME_URL
    assert normalize_user_input("view-source:https://google.com") == HOME_URL
    assert normalize_user_input("customscheme:payload") == HOME_URL
    assert normalize_user_input("https://example.com/a\r\n\x00b") == "https://example.com/ab"

    # Query Google legittime (inclusa ricerca con due punti) e UTF-8 multi-byte
    assert normalize_user_input("motore stirling") == "https://www.google.com/search?q=motore+stirling"
    assert normalize_user_input("motore: ciclo stirling") == (
        "https://www.google.com/search?q=motore%3A+ciclo+stirling"
    )
    dirty_utf8 = (
        "https://www.example.com/percorso-è-à-🚀?q=" + ("è" * 400)
        + "&utm_source=ads&fbclid=XYZ999&gclid=ABC#sezione"
    )
    clean_utf8 = SHIELD.sanitize_url(dirty_utf8)
    assert "utm_source" not in clean_utf8 and "fbclid" not in clean_utf8 and clean_utf8.endswith("#sezione")

    # Verifica contesto TLS (certifi + TLS >= 1.2) e blocco redirect downgrade/SSRF
    ctx = ThreatIntelManager._build_ssl_context()
    assert ctx.check_hostname is True and ctx.verify_mode == ssl.CERT_REQUIRED
    if hasattr(ssl, "TLSVersion"):
        assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2

    redir_handler = _HttpsOnlyRedirectHandler()
    for bad_redir in ("http://downgrade.example/feed.txt", "file:///etc/passwd", ""):
        blocked_redir = False
        try:
            redir_handler.redirect_request(None, None, 302, "Found", {}, bad_redir)
        except urllib.error.URLError:
            blocked_redir = True
        assert blocked_redir, f"Redirect pericoloso non bloccato: {bad_redir}"

    # Test Parser multi-formato, scrittura atomica, SHA-256 anti-manomissione e clock skew
    sample_feed = """
    # Commento header
    ! Adblock comment
    malware-dropper.example
    0.0.0.0 botnet-c2.invalid # inline comment
    127.0.0.1   PHISH-BANK-LOGIN.TEST
    ::1 cryptojack.miner.test
    invalid domain with spaces
    localhost
    google.com
    gstatic.com
    github.com
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        mgr = ThreatIntelManager(storage_dir=tmp_dir, bridge=SHIELD, ttl_seconds=43200)
        assert mgr._download_feed_capped("http://insecure.example/feed.txt") is None

        parsed: Set[str] = set()
        added = mgr.parse_feed_text(sample_feed, parsed)
        assert added >= 4
        assert "malware-dropper.example" in parsed
        assert "botnet-c2.invalid" in parsed
        assert "phish-bank-login.test" in parsed
        assert "cryptojack.miner.test" in parsed

        count, digest = mgr.save_domains_atomically(parsed, ["unit_test_feed"], now_ts=1_000_000.0)
        assert count == len(parsed) and len(digest) == 64
        assert mgr.verify_cache_integrity() is True
        assert mgr.is_cache_fresh(now_ts=1_000_500.0) is True
        assert mgr.is_cache_fresh(now_ts=1_050_000.0) is False
        assert mgr.is_cache_fresh(now_ts=999_000.0) is False  # Clock skew negativo rifiutato

        # Simulazione manomissione file cache su disco: SHA-256 deve fallire
        mgr.cache_file.write_text("tampered.evil.test\n", encoding="utf-8")
        assert mgr.verify_cache_integrity() is False
        assert mgr.load_cached_into_core() == -2

        # Ripristino cache autentica e test resilienza su JSON metadati corrotto
        mgr.save_domains_atomically(parsed, ["unit_test_feed"], now_ts=1_000_000.0)
        mgr.meta_file.write_text('{"updated_utc": "not-a-number", "sha256": "' + digest + '"}', encoding="utf-8")
        assert mgr.is_cache_fresh(now_ts=1_000_100.0) is False

        # Ripristino finale pulito per Fase B
        mgr.save_domains_atomically(parsed, ["unit_test_feed"], now_ts=1_000_000.0)
        print("[TEST OK - FASE A] Allowlist URL, TLS certifi, Redirect Guard, SHA-256 e Clock Skew verificati.")

        # --- FASE B: Core Nativo C++17, Bulk Loader, Anti-Poisoning & Concorrenza ---
        if not SHIELD.is_available:
            print("[INFO - FASE B] libstrong_shield_host.so non presente: test C++17 saltati.")
            return

        SHIELD.reset_stats()
        assert SHIELD.add_blocked_domain("custom-rule.test") is True

        loaded_count = mgr.load_cached_into_core()
        assert loaded_count == 4, f"Attesi 4 domini validi (i 3 protetti scartati), ottenuti: {loaded_count}"

        # 1. Anti-Poisoning: google.com, gstatic.com e github.com NON devono essere bloccati
        assert SHIELD.should_block("https://www.google.com/search?q=stirling") is False
        assert SHIELD.should_block("https://gemini.google.com/app") is False
        assert SHIELD.should_block("https://www.gstatic.com/images/logo.png") is False
        assert SHIELD.should_block("https://github.com/EratonHuaikm") is False

        # 2. Threat Intelligence attiva in tempo reale (Malware, Botnet C2, Phishing + sottodomini)
        assert SHIELD.should_block("https://dl.malware-dropper.example/payload.apk") is True
        assert SHIELD.should_block("https://c2.botnet-c2.invalid/gate.php") is True
        assert SHIELD.should_block("https://secure.phish-bank-login.test/auth") is True
        assert SHIELD.should_block("https://cryptojack.miner.test/wasm.js") is True

        # 3. Regole chirurgiche built-in + regola custom preservate dopo hot-reload
        assert SHIELD.should_block("https://stats.g.doubleclick.net/r/collect") is True
        assert SHIELD.should_block("https://sub.custom-rule.test/beacon") is True

        # 4. Stress Test di Concorrenza: 8 thread in lettura + hot-reload simultaneo in scrittura
        SHIELD.reset_stats()
        test_urls = [
            "https://c2.botnet-c2.invalid/ping",
            "https://www.google.com/search?q=test",
            "https://static.hotjar.com/c/hotjar.js",
            "https://github.com/EratonHuaikm",
        ] * 250

        reload_done = threading.Event()

        def hot_reload_worker() -> None:
            for _ in range(5):
                mgr.load_cached_into_core()
                time.sleep(0.002)
            reload_done.set()

        t_reload = threading.Thread(target=hot_reload_worker)
        t_reload.start()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(SHIELD.should_block, test_urls))
        t_reload.join(timeout=2.0)

        telemetry = SHIELD.get_telemetry()
        assert reload_done.is_set()
        assert sum(1 for r in results if r) == 500
        assert telemetry.total_inspected == 1000
        assert telemetry.blocked_requests == 500
        assert telemetry.threat_feed_rules == 4
        assert telemetry.active_rules >= 50

        print(f"[TEST OK - FASE B] Core C++17 + Bulk Loader + Hot-Reload Concorrente validati: {telemetry}")


if __name__ == "__main__":
    if "--test" in sys.argv:
        run_verification_suite()
    else:
        launch_strong_browser()
