#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SEI VAULT SUITE // UNIFIED ADB ENTITY (AdbAI Bridge + Comet v3.1 CMT3 Vault)
- Motore ADB unico e thread-safe (zero doppi .exe annidati, zero conflitti _MEIPASS)
- Bridge USB -> TCP:5555 con First Guide completa e licenza
- Cifratura streaming AES-256-GCM + PBKDF2-HMAC-SHA256 (formato CMT3)
- Anti-TOCTOU, sanitizzazione nomi Windows, gestione collisioni, doppia SHA-256 con rollback remoto
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import queue
import re
import secrets
import shlex
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable, Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# =====================================================================
# COSTANTI PROTOCOLLO CRITTOGRAFICO CMT3 E CONFIGURAZIONE
# =====================================================================
MAGIC = b"CMT3"
SALT_LEN = 16
NONCE_PREFIX_LEN = 8
KEY_LEN = 32
TAG_LEN = 16
KDF_ITERATIONS = 200_000
CHUNK_SIZE = 65_536  # 64 KiB
MAX_META_LEN = 8_192
MAX_CHUNK_INDEX = 0xFFFFFFFF

FLAG_META = 0x01
FLAG_DATA = 0x02
FLAG_FINAL = 0x03

REMOTE_CRYPTO_DIR = "/storage/emulated/0/Comet_Crypto"
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
WIN_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WIN_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

THEME = {
    "bg_main": "#080B11",
    "bg_card": "#101726",
    "bg_input": "#05080D",
    "border": "#1E293B",
    "cyan": "#00F0FF",
    "cyan_hover": "#38F8FF",
    "green": "#00E676",
    "green_hover": "#33EB91",
    "blue": "#2979FF",
    "red_launch": "#FF2A54",
    "red_hover": "#FF5577",
    "amber": "#FFB300",
    "amber_hover": "#FFC947",
    "purple": "#A855F7",
    "purple_hover": "#C084FC",
    "guide_bg": "#162235",
    "guide_hover": "#1F324D",
    "text_primary": "#F8FAFC",
    "text_muted": "#94A3B8",
    "text_dim": "#64748B",
}

GUIDE_TEXT = """GUIDA RAPIDA // PREPARAZIONE ANDROID (USB)

1. Dal telefono, apri [ Impostazioni ⚙️ ] e trova [ Informazioni del Telefono ].
2. Scorri fino in fondo e individua [ Numero Build ].
3. Tocca 7 volte su [ Numero Build ] finché non compare:
   "Adesso sei uno sviluppatore".
4. Sempre in Impostazioni, usa la barra di ricerca e digita [ Opzioni Sviluppo ],
   quindi apri il risultato trovato.
5. Verifica che [ Usa Opzioni Sviluppo ] sia attivo (oppure attivalo).
6. Nella stessa schermata, scorri verso il basso e attiva [ Debug USB ].
7. Collega il cavo USB al PC, accetta l'eventuale richiesta RSA sul telefono
   e torna su SEI Vault Suite per premere [ Connect Adb/PC_usb ].
   Vedrai su schermo avvenuto collegamento.

------------------------------------------------------------------------
AVVISO LEGALE & LICENZA
Informiamo gli utenti che il creatore non si assume alcuna responsabilità
per l'uso improprio del software o di qualsiasi sua parte.
Ogni responsabilità ricade esclusivamente sull'utente finale e su chi ne fa uso.
Il rilascio segue la filosofia Open Source con licenza GPLv3 GVN.

Il software è fornito "AS IS" (così com'è), senza alcuna garanzia esplicita o implicita.
The software is provided "AS IS", without warranty of any kind.

Make World Green 🌍"""


class CometCryptoError(Exception):
    """Errore crittografico, di formato o di integrità del payload CMT3."""


# =====================================================================
# UTILITY DI SICUREZZA, SHA-256 E SANITIZZAZIONE FILESYSTEM
# =====================================================================
def enable_dpi_awareness() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def calcola_sha256_file(filepath: str) -> str:
    """Calcola lo SHA-256 esadecimale di un file in streaming (RAM costante)."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(CHUNK_SIZE)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def sanitizza_nome_file(raw_name: str) -> str:
    """Elimina path traversal, caratteri illegali Windows e nomi di device riservati."""
    normalized = raw_name.replace("\\", "/").strip()
    base = normalized.rsplit("/", 1)[-1].strip()
    cleaned = WIN_INVALID_CHARS_RE.sub("_", base).rstrip(" .")

    if not cleaned or cleaned in (".", ".."):
        raise CometCryptoError("Nome file nei metadati non valido o vuoto.")

    stem, ext = os.path.splitext(cleaned)
    if stem.upper() in WIN_RESERVED_NAMES:
        cleaned = f"_{stem}{ext}"

    return cleaned


def risolvi_percorso_non_conflittuale(output_dir: str, filename: str) -> str:
    """Evita sovrascritture silenziose o PermissionError su file già aperti."""
    candidate = os.path.join(output_dir, filename)
    if not os.path.exists(candidate):
        return candidate

    stem, ext = os.path.splitext(filename)
    counter = 1
    while True:
        alt = os.path.join(output_dir, f"{stem} ({counter}){ext}")
        if not os.path.exists(alt):
            return alt
        counter += 1


def _valida_sha256_hex(valore: str, contesto: str) -> str:
    clean = valore.strip().lower()
    if not SHA256_HEX_RE.match(clean):
        raise CometCryptoError(f"Hash SHA-256 non valido ({contesto}).")
    return clean


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    if not passphrase:
        raise CometCryptoError("La chiave di cifratura non può essere vuota.")
    return hashlib.pbkdf2_hmac(
        "sha256",
        passphrase.encode("utf-8"),
        salt,
        KDF_ITERATIONS,
        dklen=KEY_LEN,
    )


def _build_nonce(nonce_prefix: bytes, chunk_index: int) -> bytes:
    if chunk_index < 0 or chunk_index > MAX_CHUNK_INDEX:
        raise CometCryptoError("Limite massimo blocchi CMT3 superato.")
    return nonce_prefix + struct.pack(">I", chunk_index)


def _build_aad(chunk_index: int, flags: int) -> bytes:
    return MAGIC + struct.pack(">IB", chunk_index, flags)


def _rimuovi_sicuro(path: Optional[str]) -> None:
    if not path or not os.path.exists(path):
        return
    try:
        size = os.path.getsize(path)
        if 0 < size <= 16 * 1024 * 1024:
            with open(path, "r+b") as f:
                f.write(b"\x00" * size)
                f.flush()
                os.fsync(f.fileno())
    except OSError:
        pass
    try:
        os.remove(path)
    except OSError:
        pass


# =====================================================================
# MOTORE CRITTOGRAFICO STREAMING CMT3 (AES-256-GCM + SHA-256)
# =====================================================================
def cifra_file_cmt3(input_path: str, output_path: str, passphrase: str) -> tuple[str, str]:
    """
    Cifra input_path in formato CMT3 (AES-256-GCM a blocchi da 64 KiB).
    Include verifica anti-TOCTOU tra calcolo hash iniziale e lettura di cifratura.
    Restituisce (plain_sha256, encrypted_sha256).
    """
    if not os.path.isfile(input_path):
        raise CometCryptoError(f"File sorgente non trovato: {input_path}")

    original_name = sanitizza_nome_file(os.path.basename(input_path))
    plain_sha256 = calcola_sha256_file(input_path)

    meta_bytes = json.dumps(
        {"name": original_name, "sha256": plain_sha256},
        ensure_ascii=False,
    ).encode("utf-8")

    if len(meta_bytes) > MAX_META_LEN:
        raise CometCryptoError("Nome file troppo lungo per l'intestazione sicura.")

    salt = secrets.token_bytes(SALT_LEN)
    nonce_prefix = secrets.token_bytes(NONCE_PREFIX_LEN)
    key = _derive_key(passphrase, salt)
    aesgcm = AESGCM(key)

    enc_hasher = hashlib.sha256()
    verify_plain_hasher = hashlib.sha256()

    try:
        with open(input_path, "rb") as fin, open(output_path, "wb") as fout:
            def _write_and_hash(data: bytes) -> None:
                fout.write(data)
                enc_hasher.update(data)

            _write_and_hash(MAGIC + salt + nonce_prefix)

            meta_ct = aesgcm.encrypt(
                _build_nonce(nonce_prefix, 0),
                meta_bytes,
                _build_aad(0, FLAG_META),
            )
            _write_and_hash(struct.pack(">BI", FLAG_META, len(meta_ct)))
            _write_and_hash(meta_ct)

            chunk_index = 1
            current = fin.read(CHUNK_SIZE)

            if not current:
                empty_ct = aesgcm.encrypt(
                    _build_nonce(nonce_prefix, chunk_index),
                    b"",
                    _build_aad(chunk_index, FLAG_FINAL),
                )
                _write_and_hash(struct.pack(">BI", FLAG_FINAL, len(empty_ct)))
                _write_and_hash(empty_ct)
            else:
                while current:
                    verify_plain_hasher.update(current)
                    nxt = fin.read(CHUNK_SIZE)
                    flags = FLAG_FINAL if not nxt else FLAG_DATA
                    ct = aesgcm.encrypt(
                        _build_nonce(nonce_prefix, chunk_index),
                        current,
                        _build_aad(chunk_index, flags),
                    )
                    _write_and_hash(struct.pack(">BI", flags, len(ct)))
                    _write_and_hash(ct)
                    chunk_index += 1
                    current = nxt

        if verify_plain_hasher.hexdigest() != plain_sha256:
            raise CometCryptoError(
                "Il file sorgente è stato modificato da un altro processo durante la cifratura. Riprova."
            )

        return plain_sha256, enc_hasher.hexdigest()

    except Exception as ex:
        _rimuovi_sicuro(output_path)
        if isinstance(ex, CometCryptoError):
            raise
        raise CometCryptoError(f"Errore durante la cifratura: {ex}") from ex


def decifra_file_cmt3(input_path: str, output_dir: str, passphrase: str) -> tuple[str, str, bool]:
    """
    Decifra un file .comet (CMT3) ricostruendolo con nome ed estensione esatti in output_dir.
    Verifica obbligatoriamente il file .sha256 companion (se presente) e lo SHA-256 interno.
    Restituisce (percorso_file_decifrato, plain_sha256_verificato, sha256_esterno_verificato).
    """
    if not os.path.isfile(input_path):
        raise CometCryptoError(f"File cifrato non trovato: {input_path}")

    sha_companion = input_path + ".sha256"
    external_sha_checked = False
    if os.path.isfile(sha_companion):
        try:
            with open(sha_companion, "r", encoding="utf-8") as sf:
                tokens = sf.read().strip().split()
        except OSError as ex:
            raise CometCryptoError(f"Impossibile leggere il file .sha256: {ex}") from ex

        if not tokens:
            raise CometCryptoError("File .sha256 companion vuoto o corrotto.")

        expected_enc_sha = _valida_sha256_hex(tokens[0], "file .sha256 companion")
        actual_enc_sha = calcola_sha256_file(input_path).lower()
        if not secrets.compare_digest(expected_enc_sha, actual_enc_sha):
            raise CometCryptoError(
                "ALLARME INTEGRITÀ: lo SHA-256 del file cifrato non corrisponde al file .sha256!\n"
                f"Atteso:   {expected_enc_sha[:16]}...\n"
                f"Rilevato: {actual_enc_sha[:16]}..."
            )
        external_sha_checked = True

    os.makedirs(output_dir, exist_ok=True)
    tmp_out = os.path.join(output_dir, f".comet_dec_{secrets.token_hex(6)}.tmp")

    try:
        with open(input_path, "rb") as fin:
            header = fin.read(28)
            if len(header) != 28 or header[:4] != MAGIC:
                raise CometCryptoError("File non valido o non cifrato in formato COMET (CMT3).")

            salt = header[4:20]
            nonce_prefix = header[20:28]
            key = _derive_key(passphrase, salt)
            aesgcm = AESGCM(key)

            meta_hdr = fin.read(5)
            if len(meta_hdr) != 5:
                raise CometCryptoError("Intestazione metadati mancante.")
            flags, ct_len = struct.unpack(">BI", meta_hdr)
            if flags != FLAG_META or ct_len < TAG_LEN or ct_len > MAX_META_LEN + TAG_LEN:
                raise CometCryptoError("Blocco metadati corrotto.")

            meta_ct = fin.read(ct_len)
            if len(meta_ct) != ct_len:
                raise CometCryptoError("Blocco metadati troncato.")

            try:
                raw_meta = aesgcm.decrypt(
                    _build_nonce(nonce_prefix, 0),
                    meta_ct,
                    _build_aad(0, FLAG_META),
                )
            except InvalidTag as ex:
                raise CometCryptoError("Chiave errata oppure file cifrato manomesso.") from ex

            try:
                meta = json.loads(raw_meta.decode("utf-8"))
                if not isinstance(meta, dict):
                    raise ValueError("Struttura metadati non valida.")
            except (UnicodeDecodeError, ValueError) as ex:
                raise CometCryptoError("Metadati decifrati corrotti.") from ex

            safe_name = sanitizza_nome_file(str(meta.get("name", "")))
            expected_plain_sha = _valida_sha256_hex(
                str(meta.get("sha256", "")),
                "metadati interni",
            )

            plain_hasher = hashlib.sha256()
            chunk_index = 1
            seen_final = False

            with open(tmp_out, "wb") as fout:
                while True:
                    rec_hdr = fin.read(5)
                    if not rec_hdr:
                        break
                    if len(rec_hdr) != 5:
                        raise CometCryptoError("Header blocco dati troncato.")

                    flags, ct_len = struct.unpack(">BI", rec_hdr)
                    if flags not in (FLAG_DATA, FLAG_FINAL):
                        raise CometCryptoError(f"Flag blocco non valido: {flags}")
                    if ct_len < TAG_LEN or ct_len > CHUNK_SIZE + TAG_LEN:
                        raise CometCryptoError("Dimensione blocco fuori limite.")

                    ct = fin.read(ct_len)
                    if len(ct) != ct_len:
                        raise CometCryptoError("Dati blocco troncati.")

                    try:
                        pt = aesgcm.decrypt(
                            _build_nonce(nonce_prefix, chunk_index),
                            ct,
                            _build_aad(chunk_index, flags),
                        )
                    except InvalidTag as ex:
                        raise CometCryptoError("Tag AEAD non valido: chiave errata o file corrotto.") from ex

                    fout.write(pt)
                    plain_hasher.update(pt)
                    chunk_index += 1

                    if flags == FLAG_FINAL:
                        seen_final = True
                        if fin.read(1):
                            raise CometCryptoError("Rilevati dati residui non autenticati dopo EOF.")
                        break

            if not seen_final:
                raise CometCryptoError("File cifrato incompleto: marcatore EOF assente.")

            actual_plain_sha = plain_hasher.hexdigest().lower()
            if not secrets.compare_digest(expected_plain_sha, actual_plain_sha):
                raise CometCryptoError("Verifica SHA-256 del file ricostruito fallita.")

            final_path = risolvi_percorso_non_conflittuale(output_dir, safe_name)
            os.replace(tmp_out, final_path)
            return final_path, actual_plain_sha, external_sha_checked

    except Exception as ex:
        _rimuovi_sicuro(tmp_out)
        if isinstance(ex, CometCryptoError):
            raise
        raise CometCryptoError(f"Errore durante la decifratura: {ex}") from ex


# =====================================================================
# CORE ADB UNIFICATO (SINGLETON THREAD-SAFE)
# =====================================================================
class UnifiedAdbCore:
    def __init__(self, app_dir: str) -> None:
        self.app_dir = app_dir
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self.adb_path = self._resolve_adb_path(app_dir)
        self.adb_dir = os.path.dirname(self.adb_path) if os.path.isabs(self.adb_path) else app_dir
        self._active_serial: Optional[str] = None
        self._tcp_enabled = False

    @staticmethod
    def _resolve_adb_path(app_dir: str) -> str:
        candidates: list[str] = []
        meipass = getattr(sys, "_MEIPASS", None)
        if getattr(sys, "frozen", False) and meipass:
            candidates.append(os.path.join(meipass, "adb.exe"))
        candidates.append(os.path.join(app_dir, "adb.exe"))
        candidates.append(os.path.join(os.getcwd(), "adb.exe"))
        for path in candidates:
            if os.path.isfile(path):
                return path
        return "adb"

    def is_embedded(self) -> bool:
        return os.path.isabs(self.adb_path)

    def get_serial(self) -> Optional[str]:
        with self._state_lock:
            return self._active_serial

    def set_serial(self, serial: Optional[str], tcp_enabled: Optional[bool] = None) -> None:
        with self._state_lock:
            self._active_serial = serial
            if tcp_enabled is not None:
                self._tcp_enabled = tcp_enabled

    def is_tcp_enabled(self) -> bool:
        with self._state_lock:
            return self._tcp_enabled

    def run(
        self,
        args: list[str],
        timeout: int = 120,
        use_serial: bool = True,
    ) -> subprocess.CompletedProcess:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with self._lock:
            serial = self.get_serial()
            cmd = [self.adb_path, *args]
            if use_serial and serial and args and args[0] != "devices":
                cmd = [self.adb_path, "-s", serial, *args]
            return subprocess.run(
                cmd,
                cwd=self.adb_dir if os.path.isdir(self.adb_dir) else None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=flags,
            )


# =====================================================================
# PULSANTE TATTICO UI (DPI-SAFE)
# =====================================================================
class TacticalButton(tk.Label):
    def __init__(
        self,
        parent,
        text: str,
        command,
        bg_color: str,
        hover_color: str,
        fg_color: str = "#06090E",
        font=("Consolas", 9, "bold"),
        width: int | None = None,
        padx: int = 10,
        pady: int = 7,
        enabled: bool = True,
    ):
        kwargs = {
            "text": text,
            "font": font,
            "bg": bg_color if enabled else "#1E293B",
            "fg": fg_color if enabled else "#64748B",
            "padx": padx,
            "pady": pady,
            "cursor": "hand2" if enabled else "arrow",
        }
        if width is not None:
            kwargs["width"] = width

        super().__init__(parent, **kwargs)
        self._command = command
        self._bg_color = bg_color
        self._hover_color = hover_color
        self._fg_color = fg_color
        self._enabled = enabled

        self.bind("<Enter>", lambda _e: self._enabled and self.config(bg=self._hover_color))
        self.bind("<Leave>", lambda _e: self._enabled and self.config(bg=self._bg_color))
        self.bind("<Button-1>", lambda _e: self._enabled and callable(self._command) and self._command())

    def set_enabled(self, state: bool) -> None:
        self._enabled = state
        self.config(
            bg=self._bg_color if state else "#1E293B",
            fg=self._fg_color if state else "#64748B",
            cursor="hand2" if state else "arrow",
        )

    def set_palette(self, bg_color: str, hover_color: str, fg_color: str = "#06090E") -> None:
        self._bg_color = bg_color
        self._hover_color = hover_color
        self._fg_color = fg_color
        if self._enabled:
            self.config(bg=self._bg_color, fg=self._fg_color)


# =====================================================================
# APPLICAZIONE UNIFICATA SEI VAULT SUITE
# =====================================================================
class SEIVaultSuiteApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SEI VAULT SUITE // UNIFIED ADB CORE (AdbAI + COMET v3.1)")
        self.root.configure(bg=THEME["bg_main"])

        scr_h = self.root.winfo_screenheight()
        init_h = min(660, max(560, scr_h - 90))
        self.root.geometry(f"640x{init_h}")
        self.root.minsize(580, 540)
        self.root.resizable(True, True)

        self.app_dir = self._risolvi_cartella_app()
        self.dir_ricevuti = os.path.join(self.app_dir, "Comet_Ricevuti")
        self.dir_decifrati = os.path.join(self.app_dir, "Comet_Decifrati")
        self.core = UnifiedAdbCore(self.app_dir)

        self.filepath = ""
        self.target_path = REMOTE_CRYPTO_DIR
        self._busy = False
        self._closing = False
        self._key_visible = False
        self._last_progress = 0.0
        self._guide_win: Optional[tk.Toplevel] = None
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._pump_job: Optional[str] = None

        self._build_hud()
        self._bind_shortcuts()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._pump_ui()
        self.verifica_connessione_async()

    @staticmethod
    def _risolvi_cartella_app() -> str:
        if getattr(sys, "frozen", False):
            return os.path.dirname(os.path.abspath(sys.executable))
        return os.path.dirname(os.path.abspath(__file__))

    @staticmethod
    def _abbrevia_percorso(path: str, max_len: int = 34) -> str:
        if len(path) <= max_len:
            return path
        return "..." + path[-(max_len - 3):]

    def _build_hud(self) -> None:
        header = tk.Frame(self.root, bg=THEME["bg_card"], highlightthickness=1, highlightbackground=THEME["border"])
        header.pack(fill="x", padx=14, pady=(10, 5))

        top_row = tk.Frame(header, bg=THEME["bg_card"])
        top_row.pack(fill="x", padx=12, pady=(8, 2))

        tk.Label(
            top_row,
            text="SEI // UNIFIED ADB SUITE",
            bg=THEME["bg_card"],
            fg=THEME["cyan"],
            font=("Consolas", 12, "bold"),
        ).pack(side="left")

        self.lbl_badge_adb = tk.Label(
            top_row,
            text="● VERIFICA LINK...",
            bg=THEME["bg_card"],
            fg=THEME["amber"],
            font=("Consolas", 9, "bold"),
            cursor="hand2",
        )
        self.lbl_badge_adb.pack(side="right")
        self.lbl_badge_adb.bind("<Button-1>", lambda _e: self.verifica_connessione_async(force=True))

        sub_row = tk.Frame(header, bg=THEME["bg_card"])
        sub_row.pack(fill="x", padx=12, pady=(0, 8))

        tk.Label(
            sub_row,
            text="CORE SBRW-GE | SINGLE ADB | AES-256-GCM + SHA-256 | ZERO CLOUD",
            bg=THEME["bg_card"],
            fg=THEME["text_muted"],
            font=("Consolas", 8),
        ).pack(side="left")

        tk.Label(
            sub_row,
            text="[CLICCA STATO PER AGGIORNARE]",
            bg=THEME["bg_card"],
            fg=THEME["text_dim"],
            font=("Consolas", 7),
        ).pack(side="right")

        tabs = tk.Frame(self.root, bg=THEME["bg_main"])
        tabs.pack(fill="x", padx=14, pady=4)
        tabs.columnconfigure(0, weight=1, uniform="tabs")
        tabs.columnconfigure(1, weight=1, uniform="tabs")

        self.btn_tab_bridge = TacticalButton(
            tabs,
            "🐺 LUPO VERDE // AdbAI Bridge (TCP:5555)",
            lambda: self._show_tab("bridge"),
            bg_color="#0B3B28",
            hover_color="#115238",
            fg_color=THEME["green"],
            pady=8,
        )
        self.btn_tab_bridge.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.btn_tab_comet = TacticalButton(
            tabs,
            "🐺 LUPO BLU // Comet v3.1 Vault",
            lambda: self._show_tab("comet"),
            bg_color="#102854",
            hover_color="#183B7C",
            fg_color=THEME["cyan"],
            pady=8,
        )
        self.btn_tab_comet.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        self.stage = tk.Frame(self.root, bg=THEME["bg_main"])
        self.stage.pack(fill="x", padx=14, pady=2)

        self.frame_bridge = tk.Frame(self.stage, bg=THEME["bg_card"], highlightthickness=1, highlightbackground=THEME["border"])
        self.frame_comet = tk.Frame(self.stage, bg=THEME["bg_main"])
        self._build_bridge_tab()
        self._build_comet_tab()

        log_frame = tk.Frame(self.root, bg=THEME["bg_input"], highlightthickness=1, highlightbackground=THEME["border"])
        log_frame.pack(fill="both", expand=True, padx=14, pady=(6, 10))

        log_header = tk.Frame(log_frame, bg="#0D131F")
        log_header.pack(fill="x")

        tk.Label(
            log_header,
            text=" TELEMETRIA E LOG DI SISTEMA",
            bg="#0D131F",
            fg=THEME["cyan"],
            font=("Consolas", 8, "bold"),
            pady=3,
        ).pack(side="left")

        tk.Label(
            log_header,
            text=f"MOTORE: {'EMBEDDED ADB' if self.core.is_embedded() else 'SYSTEM ADB'} ",
            bg="#0D131F",
            fg=THEME["green"],
            font=("Consolas", 8),
        ).pack(side="right")

        log_body = tk.Frame(log_frame, bg=THEME["bg_input"])
        log_body.pack(fill="both", expand=True)

        scrollbar = tk.Scrollbar(log_body, orient="vertical")
        scrollbar.pack(side="right", fill="y")

        self.txt_log = tk.Text(
            log_body,
            height=6,
            bg=THEME["bg_input"],
            fg=THEME["green"],
            font=("Consolas", 8),
            relief="flat",
            state="disabled",
            wrap="word",
            padx=8,
            pady=5,
            yscrollcommand=scrollbar.set,
        )
        self.txt_log.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.txt_log.yview)

        self.txt_log.tag_configure("ok", foreground=THEME["green"])
        self.txt_log.tag_configure("info", foreground=THEME["cyan"])
        self.txt_log.tag_configure("warn", foreground=THEME["amber"])
        self.txt_log.tag_configure("err", foreground=THEME["red_launch"])

        self.scrivi_log(f"SEI Vault Suite operativo. Cartella .exe: {self.app_dir}", "info")
        self._show_tab("bridge")

    def _build_bridge_tab(self) -> None:
        tk.Label(
            self.frame_bridge,
            text="[AdbAI] USB-TO-TCP 5555 BRIDGE",
            bg=THEME["bg_card"],
            fg=THEME["green"],
            font=("Consolas", 10, "bold"),
        ).pack(anchor="w", padx=12, pady=(10, 4))

        top_row = tk.Frame(self.frame_bridge, bg=THEME["bg_card"])
        top_row.pack(fill="x", padx=12, pady=(0, 8))

        self.led = tk.Canvas(top_row, width=12, height=12, bg=THEME["bg_card"], highlightthickness=0)
        self.led.pack(side="left", padx=(0, 8))
        self.led_oval = self.led.create_oval(1, 1, 11, 11, fill="#3C4C66", outline="")

        self.status_var = tk.StringVar(value="Collega il telefono con Debug USB attivo")
        tk.Label(
            top_row,
            textvariable=self.status_var,
            bg=THEME["bg_card"],
            fg=THEME["text_primary"],
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")

        btn_row = tk.Frame(self.frame_bridge, bg=THEME["bg_card"])
        btn_row.pack(fill="x", padx=12, pady=(0, 8))
        btn_row.columnconfigure(0, weight=1)
        btn_row.columnconfigure(1, weight=2)

        self.btn_guide = TacticalButton(
            btn_row,
            "First Guide",
            self.open_guide_modal,
            bg_color=THEME["guide_bg"],
            hover_color=THEME["guide_hover"],
            fg_color=THEME["cyan"],
            pady=9,
        )
        self.btn_guide.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.btn_connect = TacticalButton(
            btn_row,
            "Connect Adb/PC_usb",
            self.on_connect_click,
            bg_color=THEME["cyan"],
            hover_color=THEME["cyan_hover"],
            fg_color="#051018",
            pady=9,
        )
        self.btn_connect.grid(row=0, column=1, sticky="ew")

        self.bar_canvas = tk.Canvas(self.frame_bridge, height=6, bg="#0B121C", highlightthickness=0)
        self.bar_canvas.pack(fill="x", padx=12, pady=(0, 12))
        self.bar_rect = self.bar_canvas.create_rectangle(0, 0, 0, 6, fill=THEME["cyan"], width=0)
        self.bar_canvas.bind("<Configure>", lambda _e: self._redraw_progress())

    def _build_comet_tab(self) -> None:
        card_key = tk.Frame(self.frame_comet, bg=THEME["bg_card"], highlightthickness=1, highlightbackground=THEME["border"])
        card_key.pack(fill="x", pady=(0, 5))

        tk.Label(
            card_key,
            text="[00] CHIAVE SEGRETA AES-256 (CIFRATURA E DECIFRATURA)",
            bg=THEME["bg_card"],
            fg=THEME["amber"],
            font=("Consolas", 9, "bold"),
        ).pack(anchor="w", padx=12, pady=(7, 4))

        key_row = tk.Frame(card_key, bg=THEME["bg_card"])
        key_row.pack(fill="x", padx=12, pady=(0, 8))

        self.var_passphrase = tk.StringVar()
        self.ent_key = tk.Entry(
            key_row,
            textvariable=self.var_passphrase,
            show="•",
            bg=THEME["bg_input"],
            fg=THEME["text_primary"],
            insertbackground=THEME["cyan"],
            font=("Consolas", 10),
            relief="flat",
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.ent_key.pack(side="left", fill="x", expand=True, ipady=4, padx=(0, 6))

        self.btn_toggle_key = TacticalButton(
            key_row, "MOSTRA", self._toggle_key_visibility,
            bg_color="#1E293B", hover_color="#334155", fg_color=THEME["cyan"], width=8, pady=5,
        )
        self.btn_toggle_key.pack(side="left", padx=(0, 6))

        self.btn_clear_key = TacticalButton(
            key_row, "PULISCI", self._pulisci_chiave,
            bg_color="#1E293B", hover_color="#334155", fg_color=THEME["amber"], width=7, pady=5,
        )
        self.btn_clear_key.pack(side="left")

        card_tx = tk.Frame(self.frame_comet, bg=THEME["bg_card"], highlightthickness=1, highlightbackground=THEME["border"])
        card_tx.pack(fill="x", pady=4)

        tk.Label(
            card_tx,
            text="[01] TRASMISSIONE CIFRATA  (PC -> TELEFONO)",
            bg=THEME["bg_card"],
            fg=THEME["text_primary"],
            font=("Consolas", 9, "bold"),
        ).pack(anchor="w", padx=12, pady=(7, 1))

        tk.Label(
            card_tx,
            text=f"Target cifrato + .sha256: {self.target_path}/",
            bg=THEME["bg_card"],
            fg=THEME["text_muted"],
            font=("Consolas", 8),
        ).pack(anchor="w", padx=12)

        sel_row = tk.Frame(card_tx, bg=THEME["bg_card"])
        sel_row.pack(fill="x", padx=12, pady=7)

        self.btn_pick = TacticalButton(
            sel_row, "SFOGLIA [Ctrl+F]", self.seleziona_file,
            bg_color=THEME["cyan"], hover_color=THEME["cyan_hover"], padx=10, pady=6,
        )
        self.btn_pick.pack(side="left", padx=(0, 8))

        self.lbl_file = tk.Label(
            sel_row,
            text=">> Nessun payload selezionato...",
            bg=THEME["bg_input"],
            fg=THEME["text_muted"],
            font=("Consolas", 8),
            anchor="w",
            padx=8,
            pady=6,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.lbl_file.pack(side="left", fill="x", expand=True)

        self.btn_start = TacticalButton(
            card_tx,
            "CIFRA + SHA-256 E LANCIA IN COMET_CRYPTO (PUSH)",
            self.lancia_cometa_async,
            bg_color=THEME["red_launch"], hover_color=THEME["red_hover"], fg_color="#FFFFFF", pady=8, enabled=False,
        )
        self.btn_start.pack(padx=12, pady=(0, 9), fill="x")

        dual_row = tk.Frame(self.frame_comet, bg=THEME["bg_main"])
        dual_row.pack(fill="x", pady=4)
        dual_row.columnconfigure(0, weight=1, uniform="ops")
        dual_row.columnconfigure(1, weight=1, uniform="ops")

        card_rx = tk.Frame(dual_row, bg=THEME["bg_card"], highlightthickness=1, highlightbackground=THEME["border"])
        card_rx.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        tk.Label(card_rx, text="[02] RIENTRO (TEL -> PC)", bg=THEME["bg_card"], fg=THEME["text_primary"], font=("Consolas", 9, "bold")).pack(anchor="w", padx=10, pady=(7, 1))
        tk.Label(card_rx, text=f"In: {self._abbrevia_percorso(self.dir_ricevuti, 30)}", bg=THEME["bg_card"], fg=THEME["text_muted"], font=("Consolas", 7)).pack(anchor="w", padx=10, pady=(0, 6))
        self.btn_pull = TacticalButton(card_rx, "ESTRAI (PULL)", self.ricevi_cometa_async, bg_color=THEME["green"], hover_color=THEME["green_hover"], fg_color="#04120B", pady=8)
        self.btn_pull.pack(padx=10, pady=(0, 9), fill="x")

        card_dec = tk.Frame(dual_row, bg=THEME["bg_card"], highlightthickness=1, highlightbackground=THEME["border"])
        card_dec.grid(row=0, column=1, sticky="nsew", padx=(4, 0))
        tk.Label(card_dec, text="[03] DECIFRATURA LOCALE", bg=THEME["bg_card"], fg=THEME["text_primary"], font=("Consolas", 9, "bold")).pack(anchor="w", padx=10, pady=(7, 1))
        tk.Label(card_dec, text=f"Out: {self._abbrevia_percorso(self.dir_decifrati, 29)}", bg=THEME["bg_card"], fg=THEME["text_muted"], font=("Consolas", 7)).pack(anchor="w", padx=10, pady=(0, 6))
        self.btn_decrypt = TacticalButton(card_dec, "DECRIPTA", self.decripta_da_ricevuti, bg_color=THEME["purple"], hover_color=THEME["purple_hover"], fg_color="#FFFFFF", pady=8)
        self.btn_decrypt.pack(padx=10, pady=(0, 9), fill="x")

    def _show_tab(self, tab: str) -> None:
        self.frame_bridge.pack_forget()
        self.frame_comet.pack_forget()
        if tab == "bridge":
            self.frame_bridge.pack(fill="x")
            self.root.update_idletasks()
            self._redraw_progress()
        else:
            self.frame_comet.pack(fill="x")

    def _redraw_progress(self) -> None:
        if not self.bar_canvas.winfo_exists():
            return
        width = max(1, self.bar_canvas.winfo_width())
        self.bar_canvas.coords(self.bar_rect, 0, 0, int(width * self._last_progress), 6)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-f>", lambda _e: self.seleziona_file())
        self.root.bind("<Control-F>", lambda _e: self.seleziona_file())

    def _pump_ui(self) -> None:
        if self._closing:
            return
        while not self._ui_queue.empty():
            try:
                cb = self._ui_queue.get_nowait()
                cb()
            except queue.Empty:
                break
            except tk.TclError:
                break
        self._pump_job = self.root.after(50, self._pump_ui)

    def _post_ui(self, cb: Callable[[], None]) -> None:
        if not self._closing:
            self._ui_queue.put(cb)

    def _on_close(self) -> None:
        if self._busy:
            if not messagebox.askyesno(
                "Operazione Attiva",
                "Un trasferimento, una cifratura o un bridge ADB è ancora in corso.\nVuoi chiudere SEI Vault Suite forzatamente?",
            ):
                return
        self._closing = True
        if self._pump_job is not None:
            try:
                self.root.after_cancel(self._pump_job)
            except tk.TclError:
                pass
        if self._guide_win is not None and self._guide_win.winfo_exists():
            try:
                self._guide_win.destroy()
            except tk.TclError:
                pass
        if hasattr(self, "var_passphrase"):
            self.var_passphrase.set("")
        self.root.destroy()

    def _toggle_key_visibility(self) -> None:
        if self._busy:
            return
        self._key_visible = not self._key_visible
        self.ent_key.config(show="" if self._key_visible else "•")
        self.btn_toggle_key.config(text="NASCONDI" if self._key_visible else "MOSTRA")

    def _pulisci_chiave(self) -> None:
        if self._busy:
            return
        self.var_passphrase.set("")
        self.scrivi_log("Chiave rimossa dal campo attivo.", "warn")

    def scrivi_log(self, messaggio: str, livello: str = "ok") -> None:
        riga = f"[{time.strftime('%H:%M:%S')}] {messaggio}\n"
        tag = livello if livello in ("ok", "info", "warn", "err") else "ok"

        def _append() -> None:
            if not self.txt_log.winfo_exists():
                return
            self.txt_log.config(state="normal")
            self.txt_log.insert("end", riga, tag)
            self.txt_log.see("end")
            self.txt_log.config(state="disabled")

        self._post_ui(_append)

    def _set_busy(self, busy: bool) -> None:
        def _apply() -> None:
            self._busy = busy
            self.btn_connect.set_enabled(not busy)
            self.btn_guide.set_enabled(not busy)
            self.btn_pick.set_enabled(not busy)
            self.btn_pull.set_enabled(not busy)
            self.btn_decrypt.set_enabled(not busy)
            self.btn_toggle_key.set_enabled(not busy)
            self.btn_clear_key.set_enabled(not busy)
            self.btn_start.set_enabled((not busy) and bool(self.filepath))
            self.ent_key.config(state="disabled" if busy else "normal")
            self.root.config(cursor="wait" if busy else "")

        self._post_ui(_apply)

    def _set_bridge_hud(self, status: str, color: str, led_color: str, fraction: float) -> None:
        self._last_progress = max(0.0, min(1.0, fraction))

        def _apply() -> None:
            self.status_var.set(status)
            self.led.itemconfigure(self.led_oval, fill=led_color)
            self.bar_canvas.itemconfigure(self.bar_rect, fill=color)
            self._redraw_progress()

        self._post_ui(_apply)

    def open_guide_modal(self) -> None:
        if self._guide_win is not None and self._guide_win.winfo_exists():
            self._guide_win.lift()
            self._guide_win.focus_force()
            return

        win = tk.Toplevel(self.root)
        self._guide_win = win
        win.title("SEI Vault Suite // First Guide")
        win.geometry("560x440")
        win.configure(bg=THEME["bg_main"])
        win.transient(self.root)

        body = tk.Frame(win, bg=THEME["bg_input"], highlightthickness=1, highlightbackground=THEME["border"])
        body.pack(fill="both", expand=True, padx=14, pady=(14, 8))

        sb = tk.Scrollbar(body, orient="vertical")
        sb.pack(side="right", fill="y")

        txt = tk.Text(
            body, bg=THEME["bg_input"], fg=THEME["text_primary"], font=("Consolas", 9),
            relief="flat", padx=12, pady=12, wrap="word", yscrollcommand=sb.set,
        )
        txt.pack(side="left", fill="both", expand=True)
        sb.config(command=txt.yview)
        txt.insert("1.0", GUIDE_TEXT)
        txt.configure(state="disabled")

        def _close() -> None:
            if self._guide_win is win:
                self._guide_win = None
            if win.winfo_exists():
                try:
                    win.grab_release()
                except tk.TclError:
                    pass
                win.destroy()

        TacticalButton(
            win, "Return / Indietro", _close,
            bg_color=THEME["cyan"], hover_color=THEME["cyan_hover"], fg_color="#051018", pady=8,
        ).pack(anchor="e", padx=14, pady=(0, 14))

        win.protocol("WM_DELETE_WINDOW", _close)
        win.bind("<Escape>", lambda _e: _close())
        win.update_idletasks()
        try:
            win.grab_set()
        except tk.TclError:
            pass

    def _query_authorized_devices(self) -> tuple[list[str], list[str]]:
        res = self.core.run(["devices"], timeout=10, use_serial=False)
        lines = [
            ln.strip() for ln in res.stdout.splitlines()
            if ln.strip() and not ln.startswith("List of devices")
        ]
        authorized = [ln.split()[0] for ln in lines if ln.endswith("\tdevice")]
        unauthorized = [ln.split()[0] for ln in lines if "unauthorized" in ln]
        return authorized, unauthorized

    def verifica_connessione_async(self, force: bool = False) -> None:
        if self._busy and not force:
            return

        def _worker() -> None:
            try:
                authorized, unauthorized = self._query_authorized_devices()
                if authorized:
                    current = self.core.get_serial()
                    target = current if current in authorized else authorized[0]
                    self.core.set_serial(target)
                    extra = f" (+{len(authorized) - 1})" if len(authorized) > 1 else ""
                    self._post_ui(lambda s=target, ex=extra: self.lbl_badge_adb.config(
                        text=f"● LINK ATTIVO: {s[:12]}{ex}", fg=THEME["green"]
                    ))
                    if len(authorized) > 1:
                        self.scrivi_log(
                            f"Rilevati {len(authorized)} dispositivi. Target bloccato su: {target}",
                            "warn",
                        )
                    else:
                        self.scrivi_log(f"Ponte ADB agganciato al dispositivo: {target}", "ok")
                elif unauthorized:
                    self.core.set_serial(None, tcp_enabled=False)
                    self._post_ui(lambda: self.lbl_badge_adb.config(
                        text="▲ AUTORIZZA DEBUG RSA", fg=THEME["amber"]
                    ))
                    self.scrivi_log("Telefono rilevato: conferma il popup RSA sullo schermo.", "warn")
                else:
                    self.core.set_serial(None, tcp_enabled=False)
                    self._post_ui(lambda: self.lbl_badge_adb.config(
                        text="○ NESSUN TELEFONO", fg=THEME["red_launch"]
                    ))
                    self.scrivi_log("Nessun dispositivo ADB connesso. Collega il cavo USB.", "warn")
            except FileNotFoundError:
                self.core.set_serial(None, tcp_enabled=False)
                self.scrivi_log("ERRORE: binario adb.exe non trovato.", "err")
            except Exception as ex:
                self.core.set_serial(None, tcp_enabled=False)
                self.scrivi_log(f"Errore verifica ADB: {ex}", "err")

        threading.Thread(target=_worker, daemon=True).start()

    def on_connect_click(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self._set_bridge_hud("Inizializzazione ADB...", THEME["cyan"], THEME["cyan"], 0.15)

        def _worker() -> None:
            tcp_opened = False
            try:
                self.scrivi_log("CMD: adb start-server", "info")
                res = self.core.run(["start-server"], timeout=15, use_serial=False)
                if res.returncode != 0:
                    self.scrivi_log(f"ERR: {(res.stderr or res.stdout).strip() or 'start-server fallito'}", "err")
                    self._set_bridge_hud("Avvio ADB fallito", THEME["red_launch"], THEME["red_launch"], 1.0)
                    return

                serial: Optional[str] = None
                for attempt in range(1, 16):
                    progress = 0.20 + (attempt / 15.0) * 0.55
                    self._set_bridge_hud(f"Ricerca device ({attempt}/15)...", THEME["cyan"], THEME["cyan"], progress)
                    authorized, unauthorized = self._query_authorized_devices()
                    if authorized:
                        serial = authorized[0]
                        self.scrivi_log(f"DEV: {serial} [device]", "ok")
                        break
                    if unauthorized:
                        self.scrivi_log("WARN: dispositivo non autorizzato (RSA)", "warn")
                        self._set_bridge_hud("Approva Debug USB sul telefono", THEME["amber"], THEME["amber"], progress)
                    time.sleep(1.5)

                if not serial:
                    self.scrivi_log("ERR: timeout attesa dispositivo", "err")
                    self._set_bridge_hud("Nessun dispositivo pronto", THEME["red_launch"], THEME["red_launch"], 1.0)
                    return

                self.core.set_serial(serial)
                self._set_bridge_hud(f"Apertura porta 5555 su {serial}...", THEME["cyan"], THEME["cyan"], 0.85)
                tcp_res = self.core.run(["tcpip", "5555"], timeout=15)
                out = (tcp_res.stdout + "\n" + tcp_res.stderr).strip()
                ok = tcp_res.returncode == 0 and "restarting in TCP mode port: 5555" in out
                self.core.set_serial(serial, tcp_enabled=ok)
                if ok:
                    tcp_opened = True
                    self.scrivi_log("OK: restarting in TCP mode port: 5555", "ok")

                    # PATCH QUI: attendi il riaggancio di adbd dopo tcpip 5555
                    ip = self._estrai_ip_device(serial)
                    if ip and not re.match(r"^\d+\.\d+\.\d+\.\d+:\d+$", serial):
                        self.core.run(["connect", f"{ip}:5555"], timeout=10, use_serial=False)

                    reattached = self._attendi_device_pronto(timeout_sec=10.0)
                    if reattached:
                        self.core.set_serial(reattached, tcp_enabled=True)
                        self.scrivi_log(f"LINK TCP/ADB riagganciato: {reattached}", "ok")
                        self._set_bridge_hud(f"Porta 5555 attiva ({reattached})", THEME["green"], THEME["green"], 1.0)
                    else:
                        self.scrivi_log("WARN: TCP:5555 aperta; in attesa di riaggancio USB/IP.", "warn")
                        self._set_bridge_hud(f"TCP:5555 aperta ({serial})", THEME["amber"], THEME["amber"], 1.0)
                else:
                    self.scrivi_log(f"ERR: {out or 'tcpip 5555 fallito'}", "err")
                    self._set_bridge_hud("Porta 5555 non aperta", THEME["red_launch"], THEME["red_launch"], 1.0)
            finally:
                self._set_busy(False)
                if not tcp_opened:
                    self.verifica_connessione_async(force=True)

        threading.Thread(target=_worker, daemon=True).start()

    def seleziona_file(self) -> None:
        if self._busy:
            return
        file_selezionato = filedialog.askopenfilename(title="Seleziona il file da cifrare e trasferire")
        if file_selezionato:
            self.filepath = file_selezionato
            nome_file = os.path.basename(self.filepath)
            dim_kb = os.path.getsize(self.filepath) / 1024.0
            self.lbl_file.config(text=f"{nome_file} ({dim_kb:.1f} KB)", fg=THEME["amber"])
            self.btn_pick.set_palette(THEME["amber"], THEME["amber_hover"])
            self.btn_start.set_enabled(True)
            self.scrivi_log(f"Payload caricato in rampa: {nome_file} ({dim_kb:.1f} KB)", "info")

    def lancia_cometa_async(self) -> None:
        if not self.filepath or self._busy:
            return

        passphrase = self.var_passphrase.get()
        if len(passphrase) < 6:
            messagebox.showwarning(
                "Chiave Richiesta",
                "Inserisci nel modulo [00] una chiave segreta di almeno 6 caratteri prima del lancio.",
            )
            return

        source_file = self.filepath
        nome_orig = os.path.basename(source_file)
        self._set_busy(True)
        self.scrivi_log(f"Cifratura AES-256-GCM + SHA-256 di '{nome_orig}' in corso...", "info")

        def _worker() -> None:
            tmp_comet = tmp_sha = None
            try:
                authorized, _ = self._query_authorized_devices()
                serial = self.core.get_serial()
                if not authorized or (serial and serial not in authorized):
                    serial = authorized[0] if authorized else None
                    self.core.set_serial(serial)
                if not serial:
                    raise RuntimeError("Nessun dispositivo ADB agganciato.")

                comet_name = f"comet_{time.strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}.comet"
                sha_name = comet_name + ".sha256"
                tmp_dir = tempfile.gettempdir()
                tmp_comet = os.path.join(tmp_dir, comet_name)
                tmp_sha = os.path.join(tmp_dir, sha_name)
                remote_comet = f"{self.target_path}/{comet_name}"
                remote_sha = f"{self.target_path}/{sha_name}"

                plain_sha, enc_sha = cifra_file_cmt3(source_file, tmp_comet, passphrase)
                with open(tmp_sha, "w", encoding="utf-8") as sf:
                    sf.write(f"{enc_sha}  {comet_name}\n")

                enc_size = os.path.getsize(tmp_comet)
                dyn_timeout = max(120, int(enc_size / (512 * 1024)) + 60)

                mk = self.core.run(["shell", "mkdir", "-p", shlex.quote(self.target_path)], timeout=15)
                if mk.returncode != 0:
                    raise RuntimeError(f"Errore accesso cartella remota: {(mk.stderr or mk.stdout).strip()}")

                res_file = self.core.run(["push", tmp_comet, remote_comet], timeout=dyn_timeout)
                if res_file.returncode != 0:
                    raise RuntimeError((res_file.stderr or res_file.stdout).strip())

                res_sha = self.core.run(["push", tmp_sha, remote_sha], timeout=30)
                if res_sha.returncode != 0:
                    self.core.run(["shell", "rm", "-f", shlex.quote(remote_comet)], timeout=15)
                    raise RuntimeError((res_sha.stderr or res_sha.stdout).strip())

                remote_check = self.core.run(["shell", "sha256sum", shlex.quote(remote_comet)], timeout=max(60, dyn_timeout // 2))
                verifica_msg = "Verificato bit-per-bit sul telefono"
                if remote_check.returncode == 0 and remote_check.stdout.strip():
                    remote_hash = remote_check.stdout.strip().split()[0].lower()
                    if not secrets.compare_digest(remote_hash, enc_sha.lower()):
                        self.core.run(["shell", "rm", "-f", shlex.quote(remote_comet), shlex.quote(remote_sha)], timeout=15)
                        raise RuntimeError("Corruzione USB rilevata: file corrotto rimosso dal telefono.")
                    self.scrivi_log(f"SHA-256 REMOTO CONFERMATO: {remote_hash[:16]}...", "ok")
                else:
                    verifica_msg = "File .sha256 allegato (sha256sum non disponibile sul device)"

                self.scrivi_log(f"SUCCESSO: '{comet_name}' archiviato in {self.target_path}/", "ok")
                self._post_ui(self._reset_after_launch)
                self._post_ui(lambda cn=comet_name, es=enc_sha, ps=plain_sha, vm=verifica_msg: messagebox.showinfo(
                    "Comet // Lancio Cifrato Completato",
                    f"File cifrato consegnato in:\n{self.target_path}/{cn}\n\n"
                    f"SHA-256 Cifrato:  {es[:24]}...\n"
                    f"SHA-256 Origine:  {ps[:24]}...\n"
                    f"Controllo USB:    {vm}",
                ))
            except Exception as ex:
                self.scrivi_log(f"ERRORE LANCIO: {ex}", "err")
                self._post_ui(lambda err=str(ex): messagebox.showerror("Errore Trasferimento", err))
            finally:
                _rimuovi_sicuro(tmp_comet)
                _rimuovi_sicuro(tmp_sha)
                self._set_busy(False)
                self.verifica_connessione_async(force=True)

        threading.Thread(target=_worker, daemon=True).start()

    def _reset_after_launch(self) -> None:
        self.filepath = ""
        self.lbl_file.config(text=">> Nessun payload selezionato...", fg=THEME["text_muted"])
        self.btn_pick.set_palette(THEME["cyan"], THEME["cyan_hover"])
        self.btn_start.set_enabled(False)

    def ricevi_cometa_async(self) -> None:
        if self._busy:
            return
        os.makedirs(self.dir_ricevuti, exist_ok=True)
        self._set_busy(True)
        self.scrivi_log(f"Controllo {self.target_path} e avvio estrazione (PULL)...", "info")

        def _worker() -> None:
            try:
                ls_res = self.core.run(["shell", "ls", "-A", shlex.quote(self.target_path)], timeout=15)
                if ls_res.returncode != 0:
                    raise RuntimeError(f"Cartella {self.target_path} non trovata o telefono disconnesso.")
                if not ls_res.stdout.strip():
                    self.scrivi_log(f"Nessun file presente in {self.target_path}.", "warn")
                    self._post_ui(lambda: messagebox.showinfo("Comet // Cartella Vuota", f"La cartella remota {self.target_path} è vuota."))
                    return

                res = self.core.run(["pull", self.target_path + "/.", self.dir_ricevuti], timeout=900)
                if res.returncode != 0:
                    raise RuntimeError((res.stderr or res.stdout).strip())
                self.scrivi_log(f"RIENTRO COMPLETATO in: {self.dir_ricevuti}", "ok")
                self._post_ui(lambda: messagebox.showinfo(
                    "Comet // Rientro Completato",
                    f"File cifrati estratti in:\n{self.dir_ricevuti}\n\nUsa 'DECRIPTA' per ricostruirli.",
                ))
            except Exception as ex:
                self.scrivi_log(f"ERRORE PULL: {ex}", "err")
                self._post_ui(lambda err=str(ex): messagebox.showerror("Errore Rientro", err))
            finally:
                self._set_busy(False)
                self.verifica_connessione_async(force=True)

        threading.Thread(target=_worker, daemon=True).start()

    def decripta_da_ricevuti(self) -> None:
        if self._busy:
            return

        passphrase = self.var_passphrase.get()
        if not passphrase:
            messagebox.showwarning("Chiave Mancante", "Inserisci prima la chiave segreta nel modulo [00] per decifrare il file.")
            return

        os.makedirs(self.dir_ricevuti, exist_ok=True)
        os.makedirs(self.dir_decifrati, exist_ok=True)

        file_cifrato = filedialog.askopenfilename(
            title="Seleziona il file cifrato (.comet) da decifrare",
            initialdir=self.dir_ricevuti,
            filetypes=[("File Cifrati COMET", "*.comet"), ("Tutti i file", "*.*")],
        )
        if not file_cifrato:
            return

        self._set_busy(True)
        self.scrivi_log(f"Decifratura e verifica SHA-256 di '{os.path.basename(file_cifrato)}'...", "info")

        def _worker() -> None:
            try:
                out_path, plain_sha, ext_sha_ok = decifra_file_cmt3(file_cifrato, self.dir_decifrati, passphrase)
                nome_ricostruito = os.path.basename(out_path)
                stato_ext = "VERIFICATO (.sha256)" if ext_sha_ok else "NON PRESENTE (autenticato via AES-GCM)"
                self.scrivi_log(f"DECIFRATURA OK: '{nome_ricostruito}'", "ok")
                self.scrivi_log(f"SHA-256 integro: {plain_sha[:16]}... -> {out_path}", "ok")

                def _prompt_open() -> None:
                    apri = messagebox.askyesno(
                        "Comet // Decifratura Completata",
                        f"File ricostruito nel formato originale esatto!\n\n"
                        f"File: {nome_ricostruito}\n"
                        f"Cartella: {self.dir_decifrati}\n"
                        f"Controllo .sha256: {stato_ext}\n"
                        f"SHA-256 Origine: {plain_sha[:24]}...\n\n"
                        "Vuoi aprire subito la cartella Comet_Decifrati?",
                    )
                    if apri and sys.platform.startswith("win"):
                        os.startfile(self.dir_decifrati)

                self._post_ui(_prompt_open)
            except Exception as ex:
                self.scrivi_log(f"ERRORE DECIFRATURA: {ex}", "err")
                self._post_ui(lambda err=str(ex): messagebox.showerror("Decifratura Fallita", err))
            finally:
                self._set_busy(False)

        threading.Thread(target=_worker, daemon=True).start()


# =====================================================================
# SELF-TEST COMPLETO (--self-test) & ENTRY POINT
# =====================================================================
def run_self_test() -> None:
    app_dir = SEIVaultSuiteApp._risolvi_cartella_app()
    core = UnifiedAdbCore(app_dir)
    print(f"[TEST] Cartella .exe/script: {app_dir}")
    print(f"[TEST] Percorso ADB risolto: {core.adb_path}")

    assert sanitizza_nome_file("../../segreto.py") == "segreto.py"
    assert sanitizza_nome_file("CON.txt") == "_CON.txt"
    assert sanitizza_nome_file("report:2026?.pdf") == "report_2026_.pdf"

    with tempfile.TemporaryDirectory() as tmp:
        for nome, contenuto in [
            ("test_script.py", b"print('SEI Vault OK')\n"),
            ("vuoto.txt", b""),
            ("binario.pyc", os.urandom(150_000)),
        ]:
            src = os.path.join(tmp, nome)
            enc = os.path.join(tmp, f"{nome}.comet")
            out_dir = os.path.join(tmp, "dec")
            with open(src, "wb") as f:
                f.write(contenuto)

            p_sha, e_sha = cifra_file_cmt3(src, enc, "ChiaveTest2026!")
            with open(enc + ".sha256", "w", encoding="utf-8") as sf:
                sf.write(f"{e_sha}  {os.path.basename(enc)}\n")

            restored1, r_sha, ext_ok = decifra_file_cmt3(enc, out_dir, "ChiaveTest2026!")
            assert os.path.basename(restored1) == nome and r_sha == p_sha and ext_ok is True
            with open(restored1, "rb") as f:
                assert f.read() == contenuto

            restored2, _, _ = decifra_file_cmt3(enc, out_dir, "ChiaveTest2026!")
            assert restored2 != restored1 and os.path.isfile(restored2)

        enc_test = os.path.join(tmp, "test_script.py.comet")
        sha_test = enc_test + ".sha256"
        fail_dir = os.path.join(tmp, "fail")

        try:
            decifra_file_cmt3(enc_test, fail_dir, "ChiaveErrata")
            raise AssertionError("Doveva fallire con chiave errata.")
        except CometCryptoError:
            pass

        with open(sha_test, "w", encoding="utf-8") as sf:
            sf.write("   ")
        try:
            decifra_file_cmt3(enc_test, fail_dir, "ChiaveTest2026!")
            raise AssertionError("Doveva fallire con .sha256 vuoto.")
        except CometCryptoError:
            pass

        os.remove(sha_test)
        with open(enc_test, "rb") as f:
            corrupted = bytearray(f.read())
        corrupted[-1] ^= 0x01
        with open(enc_test, "wb") as f:
            f.write(corrupted)
        try:
            decifra_file_cmt3(enc_test, fail_dir, "ChiaveTest2026!")
            raise AssertionError("Doveva fallire su bit-flip del ciphertext.")
        except CometCryptoError:
            pass

    print("[OK] Self-test crittografico, sicurezza nomi, collisioni e test negativi superati al 100%.")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        run_self_test()
        sys.exit(0)
    enable_dpi_awareness()
    root_win = tk.Tk()
    app = SEIVaultSuiteApp(root_win)
    root_win.mainloop()
