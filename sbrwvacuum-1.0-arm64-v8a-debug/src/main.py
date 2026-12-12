import os
import sys
import gc
import json
import time
import shutil
import tempfile
import threading
import subprocess
from dataclasses import dataclass
from typing import Tuple, Callable, Optional, List

# --- DIPENDENZE ADB (100% PURE PYTHON — ZERO CRYPTOGRAPHY) ---
import base64 as _adb_b64
import socket as _adb_socket
import struct as _adb_struct
import time as _adb_time

ADB_SHELL_IMPORT_ERROR = ""


def _pure_python_adb_keygen(filepath: str) -> None:
    """
    Genera una coppia di chiavi RSA 2048-bit nel formato nativo Android ADB
    usando esclusivamente 'rsa' + stdlib (nessuna dipendenza da cryptography).
    """
    import rsa as _rsa

    pubkey, privkey = _rsa.newkeys(2048)
    n = pubkey.n
    e = pubkey.e

    # Parametri Montgomery richiesti da AOSP libcrypto_utils (RSAPublicKey 524 byte)
    word_count = 64  # 2048 bit / 32 bit
    r32 = 1 << 32
    n0inv = (-pow(n, -1, r32)) % r32
    rr = pow(2, 4096, n)

    raw_pubkey = (
        _adb_struct.pack("<II", word_count, n0inv)
        + n.to_bytes(256, "little")
        + rr.to_bytes(256, "little")
        + _adb_struct.pack("<I", e)
    )
    pub_line = _adb_b64.b64encode(raw_pubkey).decode("ascii") + " sbrwvacuum@android\n"
    # Incapsulamento PKCS#8 (RFC 5208) richiesto da adb_shell.auth.sign_pythonrsa
    from pyasn1.codec.der import encoder as _der_encoder
    from pyasn1.type import univ as _univ
    import rsa.pem as _rsa_pem

    pkcs1_der = privkey.save_pkcs1("DER")
    alg_id = _univ.Sequence()
    alg_id.setComponentByPosition(0, _univ.ObjectIdentifier("1.2.840.113549.1.1.1"))
    alg_id.setComponentByPosition(1, _univ.Null(""))

    pkcs8_seq = _univ.Sequence()
    pkcs8_seq.setComponentByPosition(0, _univ.Integer(0))
    pkcs8_seq.setComponentByPosition(1, alg_id)
    pkcs8_seq.setComponentByPosition(2, _univ.OctetString(pkcs1_der))

    pkcs8_der = _der_encoder.encode(pkcs8_seq)
    priv_pem = _rsa_pem.save_pem(pkcs8_der, "PRIVATE KEY").decode("ascii")

    parent = os.path.dirname(filepath)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f_priv:
        f_priv.write(priv_pem)
    with open(filepath + ".pub", "w", encoding="utf-8") as f_pub:
        f_pub.write(pub_line)


try:
    from adb_shell.adb_device import AdbDeviceTcp
    from adb_shell.auth.sign_pythonrsa import PythonRSASigner
    keygen = _pure_python_adb_keygen
    ADB_SHELL_AVAILABLE = True
except Exception as _adb_exc:
    ADB_SHELL_AVAILABLE = False
    ADB_SHELL_IMPORT_ERROR = f"{type(_adb_exc).__name__}: {_adb_exc}"

# --- RILEVAMENTO AMBIENTE ANDROID ---
IS_ANDROID = "ANDROID_ARGUMENT" in os.environ

# --- COSTANTI DI SISTEMA ---
LOG_FILENAME = "SBRW_VACUUM.log"
PROTECTED_DIR_NAME = "abc"
RC_MARKER = "__SBRW_RC__:"
MAX_UI_LOG_LINES = 200

LOG_LOCK = threading.Lock()


def scrivi_log(
    messaggio: str,
    ui_callback: Optional[Callable[[str], None]] = None,
    log_dir: Optional[str] = None,
) -> str:
    """Scrive il log esclusivamente nella memoria privata dell'APK (log_dir)."""
    timestamp = time.strftime("%H:%M:%S")
    riga = f"[VACUUM {timestamp}] {messaggio}"

    if log_dir:
        log_path = os.path.join(log_dir, LOG_FILENAME)
        with LOG_LOCK:
            try:
                os.makedirs(log_dir, exist_ok=True)
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(riga + "\n")
                    f.flush()
            except OSError:
                pass

    print(riga)
    if ui_callback:
        ui_callback(riga)
    return riga


def salva_json_atomico(file_path: str, payload: dict) -> bool:
    """Salva un file JSON in modo atomico (tmp + fsync + replace) evitando corruzioni."""
    parent = os.path.dirname(os.path.abspath(file_path))
    tmp_path = None
    try:
        os.makedirs(parent, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".sbrw_", suffix=".tmp", dir=parent)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, file_path)
        return True
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        return False


def is_protected_path(path: str) -> bool:
    """Protegge rigorosamente qualsiasi percorso appartenente alla cartella /ABC/."""
    norm = os.path.normpath(os.path.abspath(path))
    parts = [p.lower() for p in norm.split(os.sep) if p]
    return PROTECTED_DIR_NAME in parts


def parse_shell_result(raw_output: str) -> Tuple[int, str]:
    """Estrae l'exit code reale e l'output pulito dal marcatore __SBRW_RC__:."""
    if not raw_output:
        return -1, ""

    idx = raw_output.rfind(RC_MARKER)
    if idx == -1:
        return -1, raw_output.strip()

    clean_out = raw_output[:idx].strip()
    rc_part = raw_output[idx + len(RC_MARKER):].strip().splitlines()
    try:
        rc = int(rc_part[0].strip()) if rc_part else -1
    except ValueError:
        rc = -1
    return rc, clean_out


# =====================================================================
# TELEMETRIA KERNEL LOCALE (STORAGE + RAM REALE)
# =====================================================================
@dataclass
class SystemSnapshot:
    storage_free_mb: float
    ram_free_mb: float


def cattura_telemetria(path: str = "/storage/emulated/0") -> SystemSnapshot:
    storage_free_mb = 0.0
    try:
        target = path if os.path.exists(path) else os.getcwd()
        usage = shutil.disk_usage(target)
        storage_free_mb = usage.free / (1024 * 1024)
    except OSError:
        pass

    ram_free_mb = 0.0
    try:
        if os.path.exists("/proc/meminfo"):
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemAvailable:"):
                        ram_free_mb = int(line.split()[1]) / 1024.0
                        break
    except (OSError, ValueError, IndexError):
        pass

    return SystemSnapshot(storage_free_mb=storage_free_mb, ram_free_mb=ram_free_mb)


# =====================================================================
# GATEWAY ADB STANDALONE (FAIL-FAST + VERIFICA EXIT CODE REALE)
# =====================================================================
class StandaloneGatewayADB:
    def __init__(
        self,
        key_dir: Optional[str] = None,
        ui_callback: Optional[Callable[[str], None]] = None,
        log_dir: Optional[str] = None,
    ):
        self.device = None
        self.is_connected = False
        self.lock = threading.Lock()
        self.ui_callback = ui_callback
        self.log_dir = log_dir
        base_dir = key_dir if key_dir else os.path.expanduser("~")
        self.adbkey_path = os.path.join(base_dir, ".sbrw_adb", "adbkey")

    def _log(self, msg: str):
        scrivi_log(msg, self.ui_callback, self.log_dir)

    def _close_unsafe(self):
        if self.device is not None:
            try:
                self.device.close()
            except Exception:
                pass
        self.device = None
        self.is_connected = False

    def disconnect(self):
        with self.lock:
            self._close_unsafe()

    def connect_local(self) -> bool:
        if not ADB_SHELL_AVAILABLE:
            self._log(f"[ERR] Modulo adb_shell non caricato: {ADB_SHELL_IMPORT_ERROR}")
            return False

        with self.lock:
            if self.is_connected and self.device:
                return True
            self._close_unsafe()
            try:
                # [SBRW_PORT_5555_CHECK]
                try:
                    with _adb_socket.create_connection(("127.0.0.1", 5555), timeout=1.5):
                        pass
                    _adb_time.sleep(0.15)
                except OSError as port_err:
                    self._log(f"[ERR] Porta ADB 127.0.0.1:5555 chiusa ({port_err}). Attiva via USB da PC: adb tcpip 5555")
                    return False
                os.makedirs(os.path.dirname(self.adbkey_path), exist_ok=True)
                if not os.path.exists(self.adbkey_path) or not os.path.exists(self.adbkey_path + ".pub"):
                    keygen(self.adbkey_path)

                with open(self.adbkey_path, "r", encoding="utf-8") as f:
                    priv_key = f.read()
                with open(self.adbkey_path + ".pub", "r", encoding="utf-8") as f:
                    pub_key = f.read()

                signer = PythonRSASigner(pub_key, priv_key)
                self.device = AdbDeviceTcp("127.0.0.1", 5555, default_transport_timeout_s=8.0)
                self.device.connect(rsa_keys=[signer], auth_timeout_s=8.0)
                self.is_connected = True
                self._log("[OK] Gateway ADB 127.0.0.1:5555 agganciato.")
                return True
            except Exception as e:
                self._close_unsafe()
                self._log(f"[ERR] ADB 5555 non raggiungibile ({e}).")
                return False

    def execute_adb(
        self,
        cmd: str,
        timeout_s: float = 15.0,
        background: bool = False,
    ) -> Tuple[bool, str]:
        """
        Esegue il comando su ADB verificando il vero exit code ($?).
        Richiede che connect_local() sia gia' stato eseguito con successo.
        """
        if not self.is_connected or not self.device:
            return False, "ADB non connesso"

        if background:
            wrapped = f"{cmd} </dev/null >/dev/null 2>&1 & printf '{RC_MARKER}%d\\n' $?"
        else:
            wrapped = f"({cmd}) 2>&1; printf '\\n{RC_MARKER}%d\\n' $?"

        try:
            with self.lock:
                raw = self.device.shell(
                    wrapped,
                    transport_timeout_s=timeout_s,
                    read_timeout_s=timeout_s,
                )
        except Exception as e:
            with self.lock:
                self._close_unsafe()
            return False, f"caduta socket: {e}"

        rc, output = parse_shell_result(raw or "")
        lowered = output.lower()
        has_runtime_error = (
            "unknown command" in lowered
            or "securityexception" in lowered
            or "exception occurred" in lowered
        )
        if rc == 0 and not has_runtime_error:
            return True, output
        detail = output.splitlines()[0][:65] if output else f"exit code {rc}"
        return False, detail


# =====================================================================
# MOTORE DI BONIFICA (ADB REALE + xADB HARDENED)
# =====================================================================
class SBRW_StandaloneVacuumCleaner:
    def __init__(
        self,
        key_dir: Optional[str] = None,
        ui_callback: Optional[Callable[[str], None]] = None,
        log_dir: Optional[str] = None,
    ):
        self.ui_callback = ui_callback
        self.log_dir = log_dir
        self.gateway = StandaloneGatewayADB(
            key_dir=key_dir,
            ui_callback=ui_callback,
            log_dir=log_dir,
        )
        self.is_cleaning = False
        self._clean_lock = threading.Lock()

    def _log(self, msg: str):
        scrivi_log(msg, self.ui_callback, self.log_dir)

    def esegui_bonifica_adb(self) -> str:
        with self._clean_lock:
            if self.is_cleaning:
                return "[VACUUM] Bonifica gia' in corso..."
            self.is_cleaning = True

        report_lines: List[str] = []
        try:
            prima = cattura_telemetria()
            self._log(
                f"[START:ADB] Storage: {prima.storage_free_mb:.1f} MB | RAM: {prima.ram_free_mb:.1f} MB"
            )

            if not self.gateway.connect_local():
                msg = "[ABORT] Porta ADB TCP 5555 non attiva o adb_shell non inizializzato."
                self._log(msg)
                return msg

            operazioni = [
                ("Trim Cache Sistema", "pm trim-caches 999999999999", 25.0, False),
                ("Chiusura Processi Background", "am kill-all", 15.0, False),
                (
                    "Pulizia Cache Esterne App",
                    'for d in /storage/emulated/0/Android/data/*/cache; do '
                    '[ -d "$d" ] && rm -rf "$d"/* 2>/dev/null; done; true',
                    20.0,
                    False,
                ),
                ("Avvio Ottimizzazione ART (BG)", "cmd package bg-dexopt-job", 10.0, True),
            ]

            for nome, comando, timeout_s, is_bg in operazioni:
                if not self.gateway.is_connected:
                    stato = f"[SKIP:ADB] {nome} (connessione persa)"
                    report_lines.append(stato)
                    self._log(stato)
                    continue

                ok, out = self.gateway.execute_adb(comando, timeout_s=timeout_s, background=is_bg)
                if ok:
                    stato = f"[OK:ADB] {nome}"
                else:
                    stato = f"[FAIL:ADB] {nome} ({out})"
                report_lines.append(stato)
                self._log(stato)

            dopo = cattura_telemetria()
            riepilogo = (
                f"[DONE] Delta Storage: {dopo.storage_free_mb - prima.storage_free_mb:+.1f} MB | "
                f"Delta RAM: {dopo.ram_free_mb - prima.ram_free_mb:+.1f} MB"
            )
            report_lines.append(riepilogo)
            self._log(riepilogo)
            return "\n".join(report_lines)
        except Exception as e:
            err = f"[ERROR] {e}"
            self._log(err)
            return err
        finally:
            self.gateway.disconnect()
            with self._clean_lock:
                self.is_cleaning = False

    def esegui_bonifica_normale(self) -> str:
        """Pulizia sicura di cache locali, miniature e residui temporanei senza ADB."""
        with self._clean_lock:
            if self.is_cleaning:
                return "[VACUUM] Bonifica gia' in corso..."
            self.is_cleaning = True

        removed_files = 0
        freed_bytes = 0
        try:
            prima = cattura_telemetria()
            self._log(
                f"[START:xADB] Pulizia normale | Storage: {prima.storage_free_mb:.1f} MB"
            )

            cache_dirs: List[str] = []
            if IS_ANDROID:
                try:
                    from jnius import autoclass
                    PythonActivity = autoclass("org.kivy.android.PythonActivity")
                    ctx = PythonActivity.mActivity
                    cache_dirs.append(ctx.getCacheDir().getAbsolutePath())
                    ext_cache = ctx.getExternalCacheDir()
                    if ext_cache is not None:
                        cache_dirs.append(ext_cache.getAbsolutePath())
                except Exception:
                    pass

            app_files = 0
            for cdir in cache_dirs:
                r_cnt, r_bytes = self._pulisci_cartella(cdir, solo_temp=False, max_depth=3)
                app_files += r_cnt
                removed_files += r_cnt
                freed_bytes += r_bytes
            self._log(f"[OK:LOCAL] Cache app bonificata ({app_files} file).")

            thumb_dirs = [
                "/storage/emulated/0/DCIM/.thumbnails",
                "/storage/emulated/0/Pictures/.thumbnails",
            ]
            t_files = 0
            for tdir in thumb_dirs:
                r_cnt, r_bytes = self._pulisci_cartella(tdir, solo_temp=False, max_depth=2)
                t_files += r_cnt
                removed_files += r_cnt
                freed_bytes += r_bytes
            self._log(f"[OK:LOCAL] Cache miniature pulita ({t_files} file).")

            temp_targets = [
                "/storage/emulated/0/Download",
                "/storage/emulated/0/Android/data",
            ]
            tmp_files = 0
            for tpath in temp_targets:
                r_cnt, r_bytes = self._pulisci_cartella(tpath, solo_temp=True, max_depth=3)
                tmp_files += r_cnt
                removed_files += r_cnt
                freed_bytes += r_bytes
            self._log(f"[OK:LOCAL] File temporanei rimossi ({tmp_files} file).")

            gc.collect()
            self._log("[OK:LOCAL] Garbage Collector locale completato.")

            dopo = cattura_telemetria()
            freed_mb = freed_bytes / (1024 * 1024)
            riepilogo = (
                f"[DONE] Rimossi: {removed_files} file ({freed_mb:.2f} MB) | "
                f"Delta Storage: {dopo.storage_free_mb - prima.storage_free_mb:+.1f} MB"
            )
            self._log(riepilogo)
            return riepilogo
        except Exception as e:
            err = f"[ERROR] {e}"
            self._log(err)
            return err
        finally:
            with self._clean_lock:
                self.is_cleaning = False

    def _pulisci_cartella(
        self,
        root_dir: str,
        solo_temp: bool = True,
        max_depth: int = 2,
    ) -> Tuple[int, int]:
        """Attraversa in sicurezza senza seguire symlink e proteggendo /ABC/."""
        count = 0
        total_bytes = 0
        if not root_dir or os.path.islink(root_dir) or not os.path.isdir(root_dir):
            return 0, 0
        if is_protected_path(root_dir):
            return 0, 0

        norm_root = os.path.normpath(os.path.abspath(root_dir))
        base_depth = norm_root.rstrip(os.sep).count(os.sep)

        try:
            for dirpath, dirnames, filenames in os.walk(norm_root, followlinks=False):
                dirnames[:] = [
                    d for d in dirnames
                    if not os.path.islink(os.path.join(dirpath, d))
                    and not is_protected_path(os.path.join(dirpath, d))
                ]

                cur_depth = dirpath.rstrip(os.sep).count(os.sep) - base_depth
                if cur_depth >= max_depth:
                    dirnames[:] = []

                if is_protected_path(dirpath):
                    continue

                for fname in filenames:
                    fpath = os.path.join(dirpath, fname)
                    if os.path.islink(fpath):
                        continue

                    if solo_temp:
                        lower = fname.lower()
                        in_cache = os.path.basename(dirpath).lower() == "cache"
                        if not (in_cache or lower.endswith((".tmp", ".temp", ".bak"))):
                            continue

                    try:
                        fsize = os.path.getsize(fpath)
                        os.remove(fpath)
                        count += 1
                        total_bytes += fsize
                    except OSError:
                        pass
        except OSError:
            pass
        return count, total_bytes


# =====================================================================
# INTERFACCIA KIVY (HOME 2 PULSANTI ROTONDI + POPUP + COUNTDOWN AUTO-EXIT)
# =====================================================================
def avvia_gui():
    from kivy.app import App
    from kivy.clock import Clock
    from kivy.core.window import Window
    from kivy.graphics import Color, Ellipse, Line, RoundedRectangle
    from kivy.metrics import dp
    from kivy.properties import BooleanProperty
    from kivy.uix.behaviors import ButtonBehavior
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.button import Button
    from kivy.uix.image import Image
    from kivy.uix.label import Label
    from kivy.uix.modalview import ModalView
    from kivy.uix.screenmanager import Screen, ScreenManager, FadeTransition
    from kivy.uix.scrollview import ScrollView
    from kivy.uix.widget import Widget

    Window.clearcolor = (0.04, 0.06, 0.09, 1)

    class AppEmblem(Widget):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.size_hint = (None, None)
            self.size = (dp(88), dp(88))
            with self.canvas:
                Color(0.08, 0.16, 0.13, 1)
                self._bg = Ellipse(pos=self.pos, size=self.size)
                Color(0.13, 0.90, 0.41, 1)
                self._outer = Line(circle=(self.center_x, self.center_y, dp(42)), width=dp(2.6))
                Color(0.13, 0.90, 0.41, 0.45)
                self._mid = Line(circle=(self.center_x, self.center_y, dp(27)), width=dp(1.8))
                Color(0.13, 0.90, 0.41, 1)
                self._core = Ellipse(
                    pos=(self.center_x - dp(10), self.center_y - dp(10)),
                    size=(dp(20), dp(20)),
                )
            self.bind(pos=self._redraw, size=self._redraw)

        def _redraw(self, *_args):
            self._bg.pos = self.pos
            self._bg.size = self.size
            self._outer.circle = (self.center_x, self.center_y, min(self.width, self.height) * 0.48)
            self._mid.circle = (self.center_x, self.center_y, min(self.width, self.height) * 0.30)
            core_d = min(self.width, self.height) * 0.22
            self._core.pos = (self.center_x - core_d / 2, self.center_y - core_d / 2)
            self._core.size = (core_d, core_d)

    class CircularButton(ButtonBehavior, Label):
        def __init__(self, bg_color, border_color, **kwargs):
            super().__init__(**kwargs)
            self._base_color = bg_color
            self._press_color = (bg_color[0] * 0.65, bg_color[1] * 0.65, bg_color[2] * 0.65, 1)
            self._border_color = border_color
            self.size_hint = (None, None)
            self.size = (dp(134), dp(134))
            self.bold = True
            self.font_size = "22sp"
            self.color = (1, 1, 1, 1)
            self.halign = "center"
            self.valign = "middle"

            with self.canvas.before:
                self._c_bg = Color(*self._base_color)
                self._ellipse = Ellipse(pos=self.pos, size=self.size)
                self._c_ring = Color(*self._border_color)
                self._ring = Line(circle=(self.center_x, self.center_y, dp(67)), width=dp(2.6))

            self.bind(pos=self._redraw, size=self._redraw)

        def _redraw(self, *_args):
            self._ellipse.pos = self.pos
            self._ellipse.size = self.size
            r = min(self.width, self.height) / 2.0
            self._ring.circle = (self.center_x, self.center_y, r)
            self.text_size = self.size

        def collide_point(self, x, y):
            r = min(self.width, self.height) / 2.0
            return (x - self.center_x) ** 2 + (y - self.center_y) ** 2 <= r ** 2

        def on_press(self):
            self._c_bg.rgba = self._press_color

        def on_release(self):
            self._c_bg.rgba = self._base_color

    class NeonCheckBox(ButtonBehavior, Widget):
        active = BooleanProperty(False)

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.size_hint = (None, None)
            self.size = (dp(28), dp(28))
            self.bind(pos=self._redraw, size=self._redraw, active=self._redraw)
            self._redraw()

        def on_release(self):
            self.active = not self.active

        def _redraw(self, *_args):
            self.canvas.clear()
            with self.canvas:
                Color(0.08, 0.35, 0.18, 1) if self.active else Color(0.10, 0.14, 0.18, 1)
                RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(6)])

                Color(0.13, 0.90, 0.41, 1) if self.active else Color(0.45, 0.55, 0.62, 1)
                Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(6)), width=dp(1.8))

                if self.active:
                    Color(0.20, 1.0, 0.48, 1)
                    Line(
                        points=[
                            self.x + self.width * 0.22, self.y + self.height * 0.50,
                            self.x + self.width * 0.43, self.y + self.height * 0.25,
                            self.x + self.width * 0.80, self.y + self.height * 0.76,
                        ],
                        width=dp(2.6),
                        cap="round",
                        joint="round",
                    )

    class ConnectPopup(ModalView):
        def __init__(
            self,
            title_text: str,
            body_text: str,
            accent_color,
            on_confirm: Callable[[bool], None],
            on_close: Callable[[], None],
            **kwargs,
        ):
            super().__init__(**kwargs)
            self.size_hint = (0.88, None)
            self.height = dp(290)
            self.auto_dismiss = True
            self.background = ""
            self.background_color = (0, 0, 0, 0)
            self._on_close_cb = on_close
            self._confirmed = False

            card = BoxLayout(orientation="vertical", padding=dp(18), spacing=dp(14))
            with card.canvas.before:
                Color(0.07, 0.11, 0.15, 1)
                self._bg = RoundedRectangle(pos=card.pos, size=card.size, radius=[dp(16)])
                Color(*accent_color)
                self._border = Line(
                    rounded_rectangle=(card.x, card.y, card.width, card.height, dp(16)),
                    width=dp(1.8),
                )
            card.bind(
                pos=lambda inst, _v: self._sync_card(inst),
                size=lambda inst, _v: self._sync_card(inst),
            )

            lbl_title = Label(
                text=f"[b]{title_text}[/b]",
                markup=True,
                size_hint_y=None,
                height=dp(30),
                color=accent_color,
                font_size="16sp",
                halign="center",
                valign="middle",
            )
            lbl_title.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            card.add_widget(lbl_title)

            lbl_body = Label(
                text=body_text,
                color=(0.86, 0.92, 0.96, 1),
                font_size="13.5sp",
                halign="center",
                valign="middle",
            )
            lbl_body.bind(size=lambda inst, val: setattr(inst, "text_size", (val[0] - dp(8), val[1])))
            card.add_widget(lbl_body)

            chk_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(10), padding=[dp(8), 0, dp(8), 0])
            self.checkbox = NeonCheckBox()
            chk_label = Button(
                text="Connetti sempre",
                background_normal="",
                background_color=(0, 0, 0, 0),
                color=(0.92, 0.96, 0.98, 1),
                font_size="14sp",
                halign="left",
                valign="middle",
            )
            chk_label.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            chk_label.bind(on_release=lambda _x: setattr(self.checkbox, "active", not self.checkbox.active))

            chk_row.add_widget(self.checkbox)
            chk_row.add_widget(chk_label)
            card.add_widget(chk_row)

            btn_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(12))
            btn_cancel = Button(
                text="ANNULLA",
                background_normal="",
                background_color=(0.18, 0.22, 0.27, 1),
                bold=True,
                font_size="14sp",
            )
            btn_cancel.bind(on_release=lambda _x: self.dismiss())

            btn_ok = Button(
                text="CONNETTI",
                background_normal="",
                background_color=accent_color,
                bold=True,
                font_size="14sp",
            )

            def _confirm(_x):
                if self._confirmed:
                    return
                self._confirmed = True
                remember = self.checkbox.active
                self.dismiss()
                on_confirm(remember)

            btn_ok.bind(on_release=_confirm)
            btn_row.add_widget(btn_cancel)
            btn_row.add_widget(btn_ok)
            card.add_widget(btn_row)

            self.add_widget(card)

        def on_dismiss(self):
            self._on_close_cb()
            return False

        def _sync_card(self, inst):
            self._bg.pos = inst.pos
            self._bg.size = inst.size
            self._border.rounded_rectangle = (inst.x, inst.y, inst.width, inst.height, dp(16))

    class SBRWVacuumApp(App):
        def build(self):
            self.title = "SBRW VACUUM"
            self._countdown_event = None
            self._countdown_sec = 3
            self._active_popup: Optional[ModalView] = None
            self._closing = False
            self._log_lines: List[str] = []

            if IS_ANDROID:
                try:
                    from android.permissions import request_permissions, Permission
                    request_permissions([
                        Permission.READ_EXTERNAL_STORAGE,
                        Permission.WRITE_EXTERNAL_STORAGE,
                    ])
                except Exception:
                    pass

            # Preferenze, chiavi ADB e .log isolati nella memoria privata dell'APK
            self.prefs_path = os.path.join(self.user_data_dir, "sbrw_prefs.json")
            self.prefs = self._carica_prefs()

            self.vacuum = SBRW_StandaloneVacuumCleaner(
                key_dir=self.user_data_dir,
                ui_callback=self.append_log_threadsafe,
                log_dir=self.user_data_dir,
            )

            self.sm = ScreenManager(transition=FadeTransition(duration=0.18))
            self.sm.add_widget(self._crea_schermata_home())
            self.sm.add_widget(self._crea_schermata_pulizia())

            Window.bind(on_keyboard=self._on_keyboard)
            return self.sm

        def _on_keyboard(self, _window, key, *_args):
            if key != 27:
                return False
            if self._active_popup is not None:
                self._active_popup.dismiss()
                return True
            if self.sm.current == "clean":
                if self.vacuum.is_cleaning:
                    return True
                self._chiudi_app()
                return True
            return False

        def _carica_prefs(self) -> dict:
            default = {"always_adb": False, "always_noadb": False}
            try:
                if os.path.exists(self.prefs_path):
                    with open(self.prefs_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    if isinstance(data, dict):
                        default["always_adb"] = bool(data.get("always_adb", False))
                        default["always_noadb"] = bool(data.get("always_noadb", False))
            except Exception:
                pass
            return default

        def _salva_prefs(self):
            salva_json_atomico(self.prefs_path, self.prefs)

        # --- SCHERMATA 1: HOME ---
        def _crea_schermata_home(self) -> Screen:
            scr = Screen(name="home")
            root = BoxLayout(orientation="vertical", padding=dp(20), spacing=dp(16))

            root.add_widget(Widget(size_hint_y=0.15))

            icon_box = BoxLayout(size_hint_y=None, height=dp(96))
            icon_box.add_widget(Widget())
            icon_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")
            if os.path.exists(icon_file):
                img = Image(source=icon_file, size_hint=(None, None), size=(dp(88), dp(88)))
                icon_box.add_widget(img)
            else:
                icon_box.add_widget(AppEmblem())
            icon_box.add_widget(Widget())
            root.add_widget(icon_box)

            lbl_brand = Label(
                text="[b]SBRW VACUUM[/b]",
                markup=True,
                size_hint_y=None,
                height=dp(36),
                color=(0.13, 0.90, 0.41, 1),
                font_size="21sp",
                halign="center",
                valign="middle",
            )
            lbl_brand.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            root.add_widget(lbl_brand)

            lbl_sub = Label(
                text="Seleziona modalita' di bonifica",
                size_hint_y=None,
                height=dp(24),
                color=(0.65, 0.74, 0.80, 1),
                font_size="13sp",
                halign="center",
                valign="middle",
            )
            lbl_sub.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            root.add_widget(lbl_sub)

            root.add_widget(Widget(size_hint_y=0.18))

            btn_row = BoxLayout(size_hint_y=None, height=dp(150), spacing=dp(24))
            btn_row.add_widget(Widget())

            btn_adb = CircularButton(
                text="Adb",
                bg_color=(0.09, 0.58, 0.27, 1),
                border_color=(0.18, 0.95, 0.45, 1),
            )
            btn_adb.bind(on_release=lambda _x: self._gestisci_click_adb())

            btn_noadb = CircularButton(
                text="×Adb",
                bg_color=(0.15, 0.28, 0.40, 1),
                border_color=(0.35, 0.68, 0.95, 1),
            )
            btn_noadb.bind(on_release=lambda _x: self._gestisci_click_noadb())

            btn_row.add_widget(btn_adb)
            btn_row.add_widget(btn_noadb)
            btn_row.add_widget(Widget())
            root.add_widget(btn_row)

            root.add_widget(Widget(size_hint_y=0.25))

            self.btn_reset_prefs = Button(
                text="Ripristina popup di conferma",
                size_hint_y=None,
                height=dp(36),
                background_normal="",
                background_color=(0, 0, 0, 0),
                color=(0.50, 0.60, 0.68, 1),
                font_size="12sp",
            )
            self.btn_reset_prefs.bind(on_release=self._reset_prefs)
            self._aggiorna_visibilita_reset()
            root.add_widget(self.btn_reset_prefs)

            scr.add_widget(root)
            return scr

        def _aggiorna_visibilita_reset(self):
            attivo = self.prefs.get("always_adb") or self.prefs.get("always_noadb")
            self.btn_reset_prefs.opacity = 1.0 if attivo else 0.0
            self.btn_reset_prefs.disabled = not attivo

        def _reset_prefs(self, *_args):
            self.prefs = {"always_adb": False, "always_noadb": False}
            self._salva_prefs()
            self._aggiorna_visibilita_reset()

        # --- SCHERMATA 2: PULIZIA + COUNTDOWN ---
        def _crea_schermata_pulizia(self) -> Screen:
            scr = Screen(name="clean")
            root = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(12))

            self.lbl_clean_header = Label(
                text="[b]SBRW VACUUM[/b]",
                markup=True,
                size_hint_y=None,
                height=dp(38),
                color=(0.13, 0.90, 0.41, 1),
                font_size="17sp",
                halign="center",
                valign="middle",
            )
            self.lbl_clean_header.bind(size=lambda inst, val: setattr(inst, "text_size", val))
            root.add_widget(self.lbl_clean_header)

            self.log_label = Label(
                text="",
                size_hint_y=None,
                halign="left",
                valign="top",
                color=(0.86, 0.93, 0.96, 1),
                font_size="13sp",
            )

            self.scroll = ScrollView(size_hint=(1, 1))
            self.scroll.add_widget(self.log_label)

            def _on_texture_resize(inst, val):
                inst.height = max(val[1], self.scroll.height)
                self.scroll.scroll_y = 0

            self.log_label.bind(
                width=lambda inst, val: setattr(inst, "text_size", (max(val - dp(12), dp(50)), None)),
                texture_size=_on_texture_resize,
            )
            root.add_widget(self.scroll)

            self.btn_done = Button(
                text="PULIZIA IN CORSO...",
                size_hint_y=None,
                height=dp(56),
                background_normal="",
                background_color=(0.18, 0.24, 0.30, 1),
                disabled=True,
                bold=True,
                font_size="16sp",
            )
            self.btn_done.bind(on_release=lambda _x: self._chiudi_app())
            root.add_widget(self.btn_done)

            scr.add_widget(root)
            return scr

        # --- GESTIONE CLICK E POPUP (CON GUARDIA DOPPIO TAP) ---
        def _apri_popup(self, title: str, body: str, color, on_confirm: Callable[[bool], None]):
            if self._active_popup is not None or self.vacuum.is_cleaning:
                return

            def _clear_ref():
                self._active_popup = None

            popup = ConnectPopup(
                title_text=title,
                body_text=body,
                accent_color=color,
                on_confirm=on_confirm,
                on_close=_clear_ref,
            )
            self._active_popup = popup
            popup.open()

        def _gestisci_click_adb(self):
            if self.vacuum.is_cleaning:
                return
            if self.prefs.get("always_adb"):
                self._avvia_schermata_pulizia(usa_adb=True)
                return

            self._apri_popup(
                title="DEBUG ADB • 127.0.0.1:5555",
                body=(
                    "Verifica porta ADB TCP 127.0.0.1:5555 (attivata da PC via USB).\n"
                    "Al primo collegamento conferma il popup di sistema Android."
                ),
                color=(0.10, 0.68, 0.32, 1),
                on_confirm=self._conferma_adb,
            )

        def _conferma_adb(self, remember: bool):
            if remember:
                self.prefs["always_adb"] = True
                self._salva_prefs()
                self._aggiorna_visibilita_reset()
            self._avvia_schermata_pulizia(usa_adb=True)

        def _gestisci_click_noadb(self):
            if self.vacuum.is_cleaning:
                return
            if self.prefs.get("always_noadb"):
                self._avvia_schermata_pulizia(usa_adb=False)
                return

            self._apri_popup(
                title="PULIZIA NORMALE • ×ADB",
                body=(
                    "Modalita' senza ADB attivo.\n"
                    "Pulisce cache locale, miniature e file temporanei accessibili."
                ),
                color=(0.20, 0.50, 0.78, 1),
                on_confirm=self._conferma_noadb,
            )

        def _conferma_noadb(self, remember: bool):
            if remember:
                self.prefs["always_noadb"] = True
                self._salva_prefs()
                self._aggiorna_visibilita_reset()
            self._avvia_schermata_pulizia(usa_adb=False)

        # --- ESECUZIONE PULIZIA + COUNTDOWN 3 SECONDI ---
        def _avvia_schermata_pulizia(self, usa_adb: bool):
            if self.vacuum.is_cleaning:
                return
            self._log_lines.clear()
            self.log_label.text = ""
            self.btn_done.disabled = True
            self.btn_done.text = "PULIZIA IN CORSO..."
            self.btn_done.background_color = (0.18, 0.24, 0.30, 1)

            if usa_adb:
                self.lbl_clean_header.text = "[b]BONIFICA ADB PROFONDA[/b]"
                self.lbl_clean_header.color = (0.13, 0.90, 0.41, 1)
            else:
                self.lbl_clean_header.text = "[b]BONIFICA NORMALE (×ADB)[/b]"
                self.lbl_clean_header.color = (0.35, 0.72, 0.98, 1)

            self.sm.current = "clean"

            def _worker():
                if usa_adb:
                    self.vacuum.esegui_bonifica_adb()
                else:
                    self.vacuum.esegui_bonifica_normale()
                Clock.schedule_once(lambda _dt: self._avvia_countdown(3), 0)

            threading.Thread(target=_worker, daemon=True).start()

        def _avvia_countdown(self, secondi: int = 3):
            if self._closing:
                return
            if self._countdown_event:
                self._countdown_event.cancel()
            self._countdown_sec = secondi
            self.btn_done.disabled = False
            self.btn_done.background_color = (0.10, 0.68, 0.32, 1)
            self.btn_done.text = f"Fatto ({self._countdown_sec})"
            self._countdown_event = Clock.schedule_interval(self._tick_countdown, 1.0)

        def _tick_countdown(self, _dt):
            self._countdown_sec -= 1
            if self._countdown_sec <= 0:
                self._chiudi_app()
                return False
            self.btn_done.text = f"Fatto ({self._countdown_sec})"
            return True

        def _chiudi_app(self):
            if self._closing:
                return
            self._closing = True
            if self._countdown_event:
                self._countdown_event.cancel()
                self._countdown_event = None
            self.vacuum.gateway.disconnect()
            if IS_ANDROID:
                try:
                    from jnius import autoclass
                    PythonActivity = autoclass("org.kivy.android.PythonActivity")
                    activity = PythonActivity.mActivity
                    try:
                        activity.finishAndRemoveTask()
                    except Exception:
                        activity.finish()
                except Exception:
                    pass
            self.stop()

        def append_log_threadsafe(self, riga: str):
            def _update(_dt):
                self._log_lines.append(riga)
                if len(self._log_lines) > MAX_UI_LOG_LINES:
                    self._log_lines = self._log_lines[-MAX_UI_LOG_LINES:]
                self.log_label.text = "\n".join(self._log_lines)
            Clock.schedule_once(_update, 0)

        def on_stop(self):
            Window.unbind(on_keyboard=self._on_keyboard)
            if self._countdown_event:
                self._countdown_event.cancel()
                self._countdown_event = None
            self.vacuum.gateway.disconnect()

    SBRWVacuumApp().run()


# =====================================================================
# TEST UNITARI AUTOMATICI (python main.py --test)
# =====================================================================
def esegui_test_unitari():
    # 1. Verifica parser exit code reale
    rc, out = parse_shell_result("Success\n__SBRW_RC__:0\n")
    assert rc == 0 and out == "Success", f"Parser RC=0 fallito: {rc}, {out}"

    rc, out = parse_shell_result("Unknown command: gc-all\n__SBRW_RC__:1\n")
    assert rc == 1 and "Unknown command" in out, f"Parser RC=1 fallito: {rc}, {out}"

    rc, out = parse_shell_result("Output senza marcatore")
    assert rc == -1, f"Parser senza marcatore doveva tornare -1, ottenuto {rc}"

    # 2. Verifica log esclusivo in memoria APK, protezione /ABC/ e JSON atomico
    with tempfile.TemporaryDirectory() as tmpdir:
        scrivi_log("TEST_LOG_INTERNO", log_dir=tmpdir)
        expected_log = os.path.join(tmpdir, LOG_FILENAME)
        assert os.path.exists(expected_log), "ERRORE: .log non scritto nella directory privata!"
        with open(expected_log, "r", encoding="utf-8") as f:
            assert "TEST_LOG_INTERNO" in f.read(), "ERRORE: contenuto .log mancante!"

        abc_dir = os.path.join(tmpdir, "ABC")
        cache_dir = os.path.join(tmpdir, "cache")
        os.makedirs(abc_dir)
        os.makedirs(cache_dir)

        protected_file = os.path.join(abc_dir, "important.tmp")
        junk_file = os.path.join(cache_dir, "old.tmp")
        safe_file = os.path.join(tmpdir, "keep.jpg")
        for p in (protected_file, junk_file, safe_file):
            with open(p, "w", encoding="utf-8") as f:
                f.write("data")

        cleaner = SBRW_StandaloneVacuumCleaner(key_dir=tmpdir, log_dir=tmpdir)
        removed, _ = cleaner._pulisci_cartella(tmpdir, solo_temp=True, max_depth=3)

        assert os.path.exists(protected_file), "ERRORE: /ABC/ non protetta!"
        assert not os.path.exists(junk_file), "ERRORE: file .tmp in cache non rimosso!"
        assert os.path.exists(safe_file), "ERRORE: file non temporaneo rimosso!"
        assert removed == 1, f"Atteso 1 file rimosso, ottenuti {removed}"

        prefs_file = os.path.join(tmpdir, "prefs.json")
        assert salva_json_atomico(prefs_file, {"always_adb": True, "always_noadb": False})
        with open(prefs_file, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        assert loaded["always_adb"] is True and loaded["always_noadb"] is False

    # 3. Verifica telemetria e disconnect idempotente
    snap = cattura_telemetria()
    assert snap.storage_free_mb >= 0.0 and snap.ram_free_mb >= 0.0
    gw = StandaloneGatewayADB()
    gw.disconnect()
    gw.disconnect()
    assert not gw.is_connected and gw.device is None

    print("[TEST OK] Tutti i controlli critici superati.")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        esegui_test_unitari()
    else:
        avvia_gui()
