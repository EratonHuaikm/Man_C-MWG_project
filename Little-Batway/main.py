import os
import sys
import time
import unittest
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

# =============================================================================
# CONFIGURAZIONE ASSET E SOGLIE DI SMILE
# =============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(BASE_DIR, "assets")

SOGLIA_TEMP_TEL_C = 39.0
INTERVALLO_POLLING_SEC = 5.0
DURATA_FUMETTO_CLICK_SEC = 4.0
DEBOUNCE_TAP_SEC = 0.25

# Mappa colori RGBA per la pallina di stato
COLORI_RGBA: Dict[str, Tuple[float, float, float, float]] = {
    "verde": (0.18, 0.80, 0.35, 1.0),
    "viola": (0.58, 0.28, 0.86, 1.0),
    "arancione": (0.96, 0.52, 0.10, 1.0),
    "gialla": (0.95, 0.84, 0.14, 1.0),
    "rossa": (0.90, 0.16, 0.16, 1.0),
    "multicolore": (0.18, 0.78, 0.88, 1.0),
}

# Palette dettagliata per il disegno vettoriale della rana
PALETTE_RANA: Dict[str, Dict[str, object]] = {
    "verde": {
        "corpo": (0.42, 0.78, 0.28, 1.0),
        "zampe": (0.34, 0.68, 0.22, 1.0),
        "bordo": (0.13, 0.30, 0.10, 1.0),
        "pancia": (0.84, 0.94, 0.58, 1.0),
        "guancia": (0.95, 0.56, 0.42, 0.85),
        "espressione": "felice",
    },
    "viola": {
        "corpo": (0.62, 0.38, 0.88, 1.0),
        "zampe": (0.52, 0.30, 0.78, 1.0),
        "bordo": (0.24, 0.11, 0.42, 1.0),
        "pancia": (0.88, 0.80, 0.98, 1.0),
        "guancia": (0.96, 0.56, 0.74, 0.85),
        "espressione": "serena",
    },
    "arancione": {
        "corpo": (0.96, 0.55, 0.16, 1.0),
        "zampe": (0.86, 0.45, 0.10, 1.0),
        "bordo": (0.44, 0.20, 0.04, 1.0),
        "pancia": (0.99, 0.87, 0.64, 1.0),
        "guancia": (0.95, 0.36, 0.28, 0.78),
        "espressione": "calma",
    },
    "gialla": {
        "corpo": (0.96, 0.84, 0.20, 1.0),
        "zampe": (0.86, 0.73, 0.12, 1.0),
        "bordo": (0.44, 0.35, 0.04, 1.0),
        "pancia": (0.99, 0.96, 0.74, 1.0),
        "guancia": (0.95, 0.54, 0.38, 0.80),
        "espressione": "stanca",
    },
    "rossa": {
        "corpo": (0.90, 0.24, 0.24, 1.0),
        "zampe": (0.78, 0.17, 0.17, 1.0),
        "bordo": (0.38, 0.06, 0.06, 1.0),
        "pancia": (0.99, 0.76, 0.74, 1.0),
        "guancia": (1.00, 0.48, 0.48, 0.75),
        "espressione": "preoccupata",
    },
    "multicolore": {
        "corpo": (0.20, 0.78, 0.74, 1.0),
        "zampe": (0.38, 0.80, 0.32, 1.0),
        "bordo": (0.10, 0.26, 0.34, 1.0),
        "pancia": (0.99, 0.94, 0.66, 1.0),
        "guancia": (0.98, 0.46, 0.68, 0.88),
        "espressione": "carica",
    },
}

MAPPA_PNG: Dict[str, str] = {
    "verde": "rana_verde.png",
    "viola": "rana_viola.png",
    "arancione": "rana_arancione.png",
    "gialla": "rana_gialla.png",
    "rossa": "rana_rossa.png",
    "multicolore": "rana_multicolore.png",
    "termometro": "termometro.png",
}


# =============================================================================
# 1. STRUTTURE DATI TELEMETRIA E STATO VISIVO
# =============================================================================
@dataclass(frozen=True)
class TelemetriaTelefono:
    percentuale: int
    temp_tel: float
    in_carica: bool
    tipo_alimentazione: str  # "AC", "USB", "WIRELESS", "NESSUNA"
    sorgente: str = "sconosciuta"


@dataclass(frozen=True)
class StatoVisivoSmile:
    chiave_rana: str
    file_rana: str
    chiave_pallina: str
    colore_pallina_rgba: Tuple[float, float, float, float]
    mostra_termometro: bool
    temp_alta: bool
    file_termometro: str
    messaggio_click: str


# =============================================================================
# 2. MOTORE LOGICO PURO (DETERMINISTICO E TESTABILE)
# =============================================================================
class MotoreSmile:
    """Traduce i dati reali di batteria e temp/tel in stati visivi senza testi superflui."""

    @staticmethod
    def fascia_colore_batteria(percentuale: int) -> str:
        pct = max(0, min(100, int(percentuale)))
        if pct >= 76:
            return "verde"
        if pct >= 56:
            return "viola"
        if pct >= 31:
            return "arancione"
        if pct >= 16:
            return "gialla"
        return "rossa"

    @classmethod
    def valuta(cls, telemetria: TelemetriaTelefono) -> StatoVisivoSmile:
        pct = max(0, min(100, int(telemetria.percentuale)))
        temp_alta = telemetria.temp_tel > SOGLIA_TEMP_TEL_C
        chiave_pallina = cls.fascia_colore_batteria(pct)

        if telemetria.in_carica:
            chiave_rana = "multicolore"
            mostra_termometro = True
            if telemetria.tipo_alimentazione == "AC":
                testo_base = "Batteria in carica (AC)"
            elif telemetria.tipo_alimentazione == "USB":
                testo_base = "Batteria in carica (USB)"
            elif telemetria.tipo_alimentazione == "WIRELESS":
                testo_base = "Batteria in carica (Wireless)"
            else:
                testo_base = "Batteria in carica"
        else:
            chiave_rana = chiave_pallina
            mostra_termometro = temp_alta
            if chiave_rana == "rossa":
                testo_base = "Mettere subito in carica!"
            else:
                testo_base = "Batteria in scarica"

        dettaglio_temp = f"Temp/Tel: {telemetria.temp_tel:.1f}°C"
        if temp_alta:
            dettaglio_temp += " (ALTA)"

        messaggio_click = f"{testo_base}\n{dettaglio_temp}"

        return StatoVisivoSmile(
            chiave_rana=chiave_rana,
            file_rana=os.path.join(ASSETS_DIR, MAPPA_PNG[chiave_rana]),
            chiave_pallina=chiave_pallina,
            colore_pallina_rgba=COLORI_RGBA[chiave_pallina],
            mostra_termometro=mostra_termometro,
            temp_alta=temp_alta,
            file_termometro=os.path.join(ASSETS_DIR, MAPPA_PNG["termometro"]),
            messaggio_click=messaggio_click,
        )


# =============================================================================
# 3. LETTORE HARDWARE REALE ANDROID (PYJNIUS -> SYSFS -> FALLBACK SICURO)
# =============================================================================
class LettoreTelemetriaAndroid:
    """
    Legge livello batteria, temp/tel (°C) e stato AC reali del dispositivo Android
    tramite Intent sticky ACTION_BATTERY_CHANGED senza richiedere root.
    """

    def __init__(self):
        self._jni_disponibile = False
        self._activity = None
        self._intent_cls = None
        self._intent_filter_cls = None
        self._battery_mgr_cls = None
        self._inizializza_jni()

    def _inizializza_jni(self) -> None:
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            self._activity = PythonActivity.mActivity
            self._intent_cls = autoclass("android.content.Intent")
            self._intent_filter_cls = autoclass("android.content.IntentFilter")
            self._battery_mgr_cls = autoclass("android.os.BatteryManager")
            if self._activity is not None:
                self._jni_disponibile = True
        except Exception:
            self._jni_disponibile = False

    def _leggi_da_android_jni(self) -> Optional[TelemetriaTelefono]:
        if not self._jni_disponibile:
            return None
        try:
            filtro = self._intent_filter_cls(self._intent_cls.ACTION_BATTERY_CHANGED)
            intent = self._activity.registerReceiver(None, filtro)
            if intent is None:
                return None

            bm = self._battery_mgr_cls
            level = intent.getIntExtra(bm.EXTRA_LEVEL, -1)
            scale = intent.getIntExtra(bm.EXTRA_SCALE, 100)
            temp_decimi = intent.getIntExtra(bm.EXTRA_TEMPERATURE, 0)
            status = intent.getIntExtra(bm.EXTRA_STATUS, -1)
            plugged = intent.getIntExtra(bm.EXTRA_PLUGGED, 0)

            pct = int(round((level * 100.0) / max(1, scale))) if level >= 0 else 0
            pct = max(0, min(100, pct))
            temp_c = round(float(temp_decimi) / 10.0, 1)

            in_carica = (
                plugged > 0
                or status == bm.BATTERY_STATUS_CHARGING
                or (status == bm.BATTERY_STATUS_FULL and plugged > 0)
            )

            if plugged == bm.BATTERY_PLUGGED_AC:
                tipo_alim = "AC"
            elif plugged == bm.BATTERY_PLUGGED_USB:
                tipo_alim = "USB"
            elif hasattr(bm, "BATTERY_PLUGGED_WIRELESS") and plugged == bm.BATTERY_PLUGGED_WIRELESS:
                tipo_alim = "WIRELESS"
            elif in_carica:
                tipo_alim = "AC"
            else:
                tipo_alim = "NESSUNA"

            return TelemetriaTelefono(
                percentuale=pct,
                temp_tel=temp_c,
                in_carica=in_carica,
                tipo_alimentazione=tipo_alim,
                sorgente="android_jni",
            )
        except Exception as e:
            print(f"[TELEMETRIA JNI] Errore lettura: {e}")
            return None

    @staticmethod
    def _leggi_file_testo(path: str) -> Optional[str]:
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    return f.read().strip()
        except OSError:
            return None
        return None

    def _leggi_da_sysfs(self) -> Optional[TelemetriaTelefono]:
        base = "/sys/class/power_supply/battery"
        cap_raw = self._leggi_file_testo(os.path.join(base, "capacity"))
        if cap_raw is None:
            return None
        try:
            pct = max(0, min(100, int(cap_raw)))
            temp_raw = self._leggi_file_testo(os.path.join(base, "temp"))
            temp_c = round(float(temp_raw) / 10.0, 1) if temp_raw else 30.0
            status_raw = (self._leggi_file_testo(os.path.join(base, "status")) or "").lower()
            ac_online = self._leggi_file_testo("/sys/class/power_supply/ac/online") == "1"
            usb_online = self._leggi_file_testo("/sys/class/power_supply/usb/online") == "1"

            in_carica = status_raw == "charging" or ac_online or usb_online
            if ac_online:
                tipo = "AC"
            elif usb_online:
                tipo = "USB"
            elif in_carica:
                tipo = "AC"
            else:
                tipo = "NESSUNA"

            return TelemetriaTelefono(
                percentuale=pct,
                temp_tel=temp_c,
                in_carica=in_carica,
                tipo_alimentazione=tipo,
                sorgente="linux_sysfs",
            )
        except ValueError:
            return None

    def leggi(self) -> TelemetriaTelefono:
        dato = self._leggi_da_android_jni()
        if dato is not None:
            return dato
        dato = self._leggi_da_sysfs()
        if dato is not None:
            return dato
        return TelemetriaTelefono(
            percentuale=85,
            temp_tel=32.0,
            in_carica=False,
            tipo_alimentazione="NESSUNA",
            sorgente="fallback_demo",
        )


# =============================================================================
# 4. GESTORE NOTIFICA FOREGROUND (SERVIZIO APK NATIVO + FALLBACK PYDROID 3)
# =============================================================================
class GestoreForegroundAndroid:
    """
    Avvia il servizio foreground nativo quando compilato in APK, oppure gestisce
    una notifica leggera di fallback su Pydroid 3 senza bloccare il desktop.
    """

    CHANNEL_ID = "smile_eco_status"
    NOTIF_ID = 4102

    def __init__(self):
        self._attivo = False
        self._servizio_apk_attivo = False
        self._notif_mgr = None
        self._context = None
        self._builder_cls = None
        self._color_cls = None
        self._icona_res_id = 0
        self._inizializza()

    def _inizializza(self) -> None:
        try:
            from jnius import autoclass
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            Context = autoclass("android.content.Context")
            NotificationManager = autoclass("android.app.NotificationManager")
            NotificationChannel = autoclass("android.app.NotificationChannel")
            BuildVersion = autoclass("android.os.Build$VERSION")

            self._context = PythonActivity.mActivity
            if self._context is None:
                return

            # 1. Tenta l'avvio del servizio background nativo (presente solo nell'APK compilato)
            try:
                pkg = self._context.getPackageName()
                service_cls = autoclass(f"{pkg}.ServiceSmileservice")
                service_cls.start(self._context, "")
                self._servizio_apk_attivo = True
                self._attivo = True
                return
            except Exception:
                self._servizio_apk_attivo = False

            # 2. Fallback notifica locale per esecuzione diretta in Pydroid 3
            self._notif_mgr = self._context.getSystemService(Context.NOTIFICATION_SERVICE)
            self._builder_cls = autoclass("android.app.Notification$Builder")
            self._color_cls = autoclass("android.graphics.Color")
            self._icona_res_id = self._context.getApplicationInfo().icon

            if BuildVersion.SDK_INT >= 26:
                canale = NotificationChannel(
                    self.CHANNEL_ID,
                    "Smile Stato Batteria",
                    NotificationManager.IMPORTANCE_LOW,
                )
                canale.setSound(None, None)
                self._notif_mgr.createNotificationChannel(canale)

            self._attivo = True
        except Exception:
            self._attivo = False

    def aggiorna_pallina(self, stato: StatoVisivoSmile) -> None:
        if not self._attivo or self._servizio_apk_attivo:
            return
        try:
            from jnius import autoclass
            BuildVersion = autoclass("android.os.Build$VERSION")
            if BuildVersion.SDK_INT >= 26:
                builder = self._builder_cls(self._context, self.CHANNEL_ID)
            else:
                builder = self._builder_cls(self._context)

            r, g, b, _ = stato.colore_pallina_rgba
            colore_int = self._color_cls.rgb(int(r * 255), int(g * 255), int(b * 255))

            builder.setSmallIcon(self._icona_res_id)
            builder.setColor(colore_int)
            builder.setContentTitle("Smile")
            builder.setContentText(stato.messaggio_click.replace("\n", " | "))
            builder.setOngoing(True)
            builder.setOnlyAlertOnce(True)
            self._notif_mgr.notify(self.NOTIF_ID, builder.build())
        except Exception:
            pass

    def chiudi(self) -> None:
        if self._attivo and not self._servizio_apk_attivo and self._notif_mgr is not None:
            try:
                self._notif_mgr.cancel(self.NOTIF_ID)
            except Exception:
                pass


# =============================================================================
# 5. INTERFACCIA KIVY "SMILE" (LAYOUT DETERMINISTICO + TOUCH CON DEBOUNCE)
# =============================================================================
def crea_app_kivy():
    from kivy.app import App
    from kivy.clock import Clock
    from kivy.core.window import Window
    from kivy.graphics import Color, Ellipse, Line, RoundedRectangle, Triangle
    from kivy.metrics import dp
    from kivy.uix.floatlayout import FloatLayout
    from kivy.uix.image import Image
    from kivy.uix.label import Label
    from kivy.uix.widget import Widget

    Window.clearcolor = (0.06, 0.08, 0.07, 1.0)

    class PallinaIndicatore(Widget):
        """Pallina colorata di stato posizionata in alto a destra."""

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._colore_rgba = COLORI_RGBA["verde"]
            with self.canvas:
                self._c_glow = Color(0.18, 0.80, 0.35, 0.28)
                self._glow = Ellipse(pos=self.pos, size=self.size)
                self._c_dot = Color(*self._colore_rgba)
                self._dot = Ellipse(pos=self.pos, size=self.size)
            self.bind(pos=self._ridisegna, size=self._ridisegna)

        def imposta_colore(self, rgba: Tuple[float, float, float, float]) -> None:
            self._colore_rgba = rgba
            self._c_glow.rgba = (rgba[0], rgba[1], rgba[2], 0.28)
            self._c_dot.rgba = rgba

        def _ridisegna(self, *args) -> None:
            diam = min(self.width, self.height)
            if diam <= 0:
                return
            cx, cy = self.center_x, self.center_y
            self._glow.pos = (cx - diam * 0.5, cy - diam * 0.5)
            self._glow.size = (diam, diam)
            d_in = diam * 0.68
            self._dot.pos = (cx - d_in * 0.5, cy - d_in * 0.5)
            self._dot.size = (d_in, d_in)

    class RanaCliccabile(FloatLayout):
        """
        Rana kawaii vettoriale con gestione diretta del touch (debounce + feedback
        di pressione). Carica automaticamente eventuali PNG inseriti in assets/.
        """

        def __init__(self, on_tap: Optional[Callable[[object], None]] = None, **kwargs):
            super().__init__(**kwargs)
            self._on_tap = on_tap
            self._ultimo_tap = 0.0
            self._scala_tap = 1.0
            self._evento_rilascio = None

            self.img = Image(
                allow_stretch=True,
                keep_ratio=True,
                size_hint=(1, 1),
                pos_hint={"center_x": 0.5, "center_y": 0.5},
                opacity=0.0,
            )
            self.add_widget(self.img)

            self._usa_fallback = True
            self._chiave_corrente = "verde"
            self._temp_alta = False
            self._chiave_render: Optional[Tuple[str, bool, float, int, int, int, int]] = None
            self.bind(pos=self._on_geometria, size=self._on_geometria)

        def on_touch_down(self, touch) -> bool:
            if getattr(touch, "is_mouse_scrolling", False):
                return False
            if not self.collide_point(*touch.pos):
                return False

            ora = time.monotonic()
            if (ora - self._ultimo_tap) < DEBOUNCE_TAP_SEC:
                return True
            self._ultimo_tap = ora

            self._anima_pressione()
            if self._on_tap is not None:
                self._on_tap(self)
            return True

        def _anima_pressione(self) -> None:
            if self._evento_rilascio is not None:
                self._evento_rilascio.cancel()
            self._imposta_scala_tap(0.93)
            self._evento_rilascio = Clock.schedule_once(lambda _dt: self._imposta_scala_tap(1.0), 0.12)

        def _imposta_scala_tap(self, valore: float) -> None:
            self._scala_tap = valore
            if self._usa_fallback:
                self._ridisegna_vettoriale()
            else:
                self.img.size_hint = (valore, valore)

        def _on_geometria(self, *args) -> None:
            if self._usa_fallback:
                self._ridisegna_vettoriale()

        def aggiorna_visual(self, file_png: str, chiave_rana: str, temp_alta: bool) -> None:
            if os.path.exists(file_png):
                if self.img.source != file_png:
                    self.img.source = file_png
                    self.img.reload()
                self.img.opacity = 1.0
                if self._usa_fallback:
                    self.canvas.before.clear()
                    self._usa_fallback = False
                    self._chiave_render = None
                return

            self.img.opacity = 0.0
            self._usa_fallback = True
            self._chiave_corrente = chiave_rana if chiave_rana in PALETTE_RANA else "verde"
            self._temp_alta = bool(temp_alta)
            self._ridisegna_vettoriale()

        def _ridisegna_vettoriale(self) -> None:
            w, h = self.size
            if w < 10 or h < 10:
                return

            firma = (
                self._chiave_corrente,
                self._temp_alta,
                round(self._scala_tap, 2),
                int(round(self.x)),
                int(round(self.y)),
                int(round(w)),
                int(round(h)),
            )
            if firma == self._chiave_render:
                return
            self._chiave_render = firma

            pal = PALETTE_RANA[self._chiave_corrente]
            c_corpo = pal["corpo"]
            c_zampe = pal["zampe"]
            c_bordo = pal["bordo"]
            c_pancia = pal["pancia"]
            c_guancia = pal["guancia"]
            espr = str(pal["espressione"])
            is_multi = self._chiave_corrente == "multicolore"

            u = min(w, h) * 0.88 * self._scala_tap
            cx, cy = self.center_x, self.center_y
            bw = max(2.5, u * 0.022)

            def ovale(x_c: float, y_c: float, ow: float, oh: float) -> None:
                Ellipse(pos=(x_c - ow * 0.5, y_c - oh * 0.5), size=(ow, oh))

            self.canvas.before.clear()
            with self.canvas.before:
                if is_multi:
                    Color(0.20, 0.82, 0.90, 0.14)
                    ovale(cx, cy - 0.02 * u, 0.96 * u, 0.92 * u)
                    Color(0.96, 0.78, 0.20, 0.12)
                    ovale(cx, cy - 0.02 * u, 0.84 * u, 0.80 * u)

                # --- 1. CONTORNO ESTERNO UNIFICATO ---
                Color(*c_bordo)
                ovale(cx - 0.28 * u, cy - 0.20 * u, 0.24 * u + 2 * bw, 0.28 * u + 2 * bw)
                ovale(cx + 0.28 * u, cy - 0.20 * u, 0.24 * u + 2 * bw, 0.28 * u + 2 * bw)
                ovale(cx - 0.34 * u, cy - 0.33 * u, 0.22 * u + 2 * bw, 0.10 * u + 2 * bw)
                ovale(cx + 0.34 * u, cy - 0.33 * u, 0.22 * u + 2 * bw, 0.10 * u + 2 * bw)
                ovale(cx, cy - 0.15 * u, 0.56 * u + 2 * bw, 0.44 * u + 2 * bw)
                ovale(cx, cy + 0.10 * u, 0.68 * u + 2 * bw, 0.44 * u + 2 * bw)
                ovale(cx - 0.20 * u, cy + 0.28 * u, 0.25 * u + 2 * bw, 0.25 * u + 2 * bw)
                ovale(cx + 0.20 * u, cy + 0.28 * u, 0.25 * u + 2 * bw, 0.25 * u + 2 * bw)

                # --- 2. ZAMPE POSTERIORI ---
                if is_multi:
                    Color(0.32, 0.80, 0.34, 1.0)
                    ovale(cx - 0.28 * u, cy - 0.20 * u, 0.24 * u, 0.28 * u)
                    ovale(cx - 0.34 * u, cy - 0.33 * u, 0.22 * u, 0.10 * u)
                    Color(0.96, 0.82, 0.18, 1.0)
                    ovale(cx + 0.28 * u, cy - 0.20 * u, 0.24 * u, 0.28 * u)
                    ovale(cx + 0.34 * u, cy - 0.33 * u, 0.22 * u, 0.10 * u)
                else:
                    Color(*c_zampe)
                    ovale(cx - 0.28 * u, cy - 0.20 * u, 0.24 * u, 0.28 * u)
                    ovale(cx + 0.28 * u, cy - 0.20 * u, 0.24 * u, 0.28 * u)
                    ovale(cx - 0.34 * u, cy - 0.33 * u, 0.22 * u, 0.10 * u)
                    ovale(cx + 0.34 * u, cy - 0.33 * u, 0.22 * u, 0.10 * u)

                # --- 3. BUSTO E PANCIA ---
                Color(*c_corpo)
                ovale(cx, cy - 0.15 * u, 0.56 * u, 0.44 * u)

                Color(*c_pancia)
                ovale(cx, cy - 0.18 * u, 0.36 * u, 0.28 * u)

                # --- 4. ZAMPINE ANTERIORI ---
                Color(*c_bordo)
                ovale(cx - 0.16 * u, cy - 0.23 * u, 0.10 * u + 1.6 * bw, 0.22 * u + 1.6 * bw)
                ovale(cx + 0.16 * u, cy - 0.23 * u, 0.10 * u + 1.6 * bw, 0.22 * u + 1.6 * bw)
                ovale(cx - 0.17 * u, cy - 0.34 * u, 0.15 * u + 1.6 * bw, 0.08 * u + 1.6 * bw)
                ovale(cx + 0.17 * u, cy - 0.34 * u, 0.15 * u + 1.6 * bw, 0.08 * u + 1.6 * bw)

                Color(*c_corpo)
                ovale(cx - 0.16 * u, cy - 0.23 * u, 0.10 * u, 0.22 * u)
                ovale(cx + 0.16 * u, cy - 0.23 * u, 0.10 * u, 0.22 * u)
                ovale(cx - 0.17 * u, cy - 0.34 * u, 0.15 * u, 0.08 * u)
                ovale(cx + 0.17 * u, cy - 0.34 * u, 0.15 * u, 0.08 * u)

                # --- 5. TESTA E ARCATE OCULARI ---
                if is_multi:
                    Color(0.64, 0.38, 0.90, 1.0)
                    ovale(cx - 0.20 * u, cy + 0.28 * u, 0.25 * u, 0.25 * u)
                    Color(0.98, 0.56, 0.16, 1.0)
                    ovale(cx + 0.20 * u, cy + 0.28 * u, 0.25 * u, 0.25 * u)
                    Color(*c_corpo)
                    ovale(cx, cy + 0.10 * u, 0.68 * u, 0.44 * u)
                else:
                    Color(*c_corpo)
                    ovale(cx - 0.20 * u, cy + 0.28 * u, 0.25 * u, 0.25 * u)
                    ovale(cx + 0.20 * u, cy + 0.28 * u, 0.25 * u, 0.25 * u)
                    ovale(cx, cy + 0.10 * u, 0.68 * u, 0.44 * u)

                Color(1.0, 1.0, 1.0, 0.12)
                ovale(cx, cy + 0.25 * u, 0.24 * u, 0.07 * u)

                # --- 6. OCCHI KAWAII ---
                for lato_x in (-1.0, 1.0):
                    ex = cx + lato_x * 0.19 * u
                    ey = cy + 0.26 * u
                    Color(0.08, 0.12, 0.08, 1.0)
                    ovale(ex, ey, 0.135 * u, 0.145 * u)
                    Color(1.0, 1.0, 1.0, 1.0)
                    ovale(ex - 0.026 * u, ey + 0.032 * u, 0.048 * u, 0.048 * u)
                    Color(1.0, 1.0, 1.0, 0.85)
                    ovale(ex + 0.026 * u, ey - 0.028 * u, 0.022 * u, 0.022 * u)

                    if espr == "stanca":
                        Color(*c_corpo)
                        RoundedRectangle(
                            pos=(ex - 0.08 * u, ey + 0.015 * u),
                            size=(0.16 * u, 0.075 * u),
                            radius=[max(2.0, 0.02 * u)],
                        )
                        Color(*c_bordo)
                        Line(
                            points=[ex - 0.075 * u, ey + 0.015 * u, ex + 0.075 * u, ey + 0.015 * u],
                            width=max(1.8, bw * 0.7),
                            cap="round",
                        )

                # --- 7. GUANCETTE E NARICI ---
                Color(*c_guancia)
                ovale(cx - 0.24 * u, cy + 0.12 * u, 0.115 * u, 0.068 * u)
                ovale(cx + 0.24 * u, cy + 0.12 * u, 0.115 * u, 0.068 * u)

                Color(*c_bordo)
                ovale(cx - 0.032 * u, cy + 0.175 * u, 0.022 * u, 0.016 * u)
                ovale(cx + 0.032 * u, cy + 0.175 * u, 0.022 * u, 0.016 * u)

                # --- 8. BOCCA ESPRESSIVA ---
                w_bocca = max(2.2, u * 0.020)
                if espr == "carica":
                    Color(0.28, 0.08, 0.14, 1.0)
                    ovale(cx, cy + 0.055 * u, 0.24 * u, 0.13 * u)
                    Color(0.98, 0.45, 0.56, 1.0)
                    ovale(cx, cy + 0.020 * u, 0.13 * u, 0.058 * u)
                    Color(*c_corpo)
                    RoundedRectangle(
                        pos=(cx - 0.15 * u, cy + 0.085 * u),
                        size=(0.30 * u, 0.075 * u),
                        radius=[2],
                    )
                    Color(*c_bordo)
                    Line(
                        bezier=[
                            cx - 0.15 * u, cy + 0.092 * u,
                            cx - 0.06 * u, cy + 0.068 * u,
                            cx + 0.06 * u, cy + 0.068 * u,
                            cx + 0.15 * u, cy + 0.092 * u,
                        ],
                        width=w_bocca,
                        cap="round",
                    )
                elif espr == "felice":
                    Color(*c_bordo)
                    Line(
                        bezier=[
                            cx - 0.18 * u, cy + 0.105 * u,
                            cx - 0.08 * u, cy + 0.005 * u,
                            cx + 0.08 * u, cy + 0.005 * u,
                            cx + 0.18 * u, cy + 0.105 * u,
                        ],
                        width=w_bocca,
                        cap="round",
                    )
                elif espr == "serena":
                    Color(*c_bordo)
                    Line(
                        bezier=[
                            cx - 0.15 * u, cy + 0.095 * u,
                            cx - 0.06 * u, cy + 0.025 * u,
                            cx + 0.06 * u, cy + 0.025 * u,
                            cx + 0.15 * u, cy + 0.095 * u,
                        ],
                        width=w_bocca,
                        cap="round",
                    )
                elif espr == "calma":
                    Color(*c_bordo)
                    Line(
                        bezier=[
                            cx - 0.13 * u, cy + 0.085 * u,
                            cx - 0.05 * u, cy + 0.050 * u,
                            cx + 0.05 * u, cy + 0.050 * u,
                            cx + 0.13 * u, cy + 0.085 * u,
                        ],
                        width=w_bocca,
                        cap="round",
                    )
                elif espr == "stanca":
                    Color(*c_bordo)
                    Line(
                        bezier=[
                            cx - 0.12 * u, cy + 0.075 * u,
                            cx - 0.04 * u, cy + 0.068 * u,
                            cx + 0.04 * u, cy + 0.078 * u,
                            cx + 0.12 * u, cy + 0.070 * u,
                        ],
                        width=w_bocca,
                        cap="round",
                    )
                else:  # "preoccupata" (rossa 0-15%)
                    Color(*c_bordo)
                    Line(
                        bezier=[
                            cx - 0.14 * u, cy + 0.045 * u,
                            cx - 0.06 * u, cy + 0.115 * u,
                            cx + 0.06 * u, cy + 0.115 * u,
                            cx + 0.14 * u, cy + 0.045 * u,
                        ],
                        width=w_bocca,
                        cap="round",
                    )

                # --- 9. GOCCIOLINA DI SUDORE SE TEMP/TEL > 39°C ---
                if self._temp_alta:
                    gx = cx + 0.30 * u
                    gy = cy + 0.19 * u
                    Color(0.32, 0.78, 0.98, 0.95)
                    ovale(gx, gy, 0.060 * u, 0.062 * u)
                    Triangle(
                        points=[
                            gx - 0.028 * u, gy + 0.010 * u,
                            gx + 0.028 * u, gy + 0.010 * u,
                            gx, gy + 0.078 * u,
                        ]
                    )
                    Color(1.0, 1.0, 1.0, 0.85)
                    ovale(gx - 0.010 * u, gy + 0.006 * u, 0.016 * u, 0.022 * u)

    class TermometroIndicatore(FloatLayout):
        """Mostra termometro.png accanto alla rana (o termometro vettoriale rifinito)."""

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.img = Image(
                allow_stretch=True,
                keep_ratio=True,
                size_hint=(1, 1),
                pos_hint={"center_x": 0.5, "center_y": 0.5},
                opacity=0.0,
            )
            self.add_widget(self.img)

            self._usa_fallback = True
            self._visibile = False
            self.bind(pos=self._ridisegna_fallback, size=self._ridisegna_fallback)

        def imposta_stato(self, visibile: bool, file_png: str) -> None:
            self._visibile = bool(visibile)
            if not self._visibile:
                self.opacity = 0.0
                return

            self.opacity = 1.0
            if os.path.exists(file_png):
                if self.img.source != file_png:
                    self.img.source = file_png
                    self.img.reload()
                self.img.opacity = 1.0
                if self._usa_fallback:
                    self.canvas.before.clear()
                    self._usa_fallback = False
            else:
                self.img.opacity = 0.0
                self._usa_fallback = True
                self._ridisegna_fallback()

        def _ridisegna_fallback(self, *args) -> None:
            if not (self._usa_fallback and self._visibile):
                return
            if self.width < 8 or self.height < 8:
                return

            h = self.height * 0.80
            w_tubo = min(self.width * 0.42, h * 0.25)
            bw = max(2.0, w_tubo * 0.14)
            cx = self.center_x
            y_base = self.center_y - h * 0.45
            d_bulbo = w_tubo * 1.65
            w_col = w_tubo * 0.50

            self.canvas.before.clear()
            with self.canvas.before:
                Color(0.22, 0.24, 0.28, 1.0)
                RoundedRectangle(
                    pos=(cx - w_tubo * 0.5 - bw, y_base + w_tubo * 0.5 - bw),
                    size=(w_tubo + 2 * bw, h - w_tubo * 0.5 + 2 * bw),
                    radius=[w_tubo * 0.5 + bw],
                )
                Ellipse(
                    pos=(cx - d_bulbo * 0.5 - bw, y_base - bw),
                    size=(d_bulbo + 2 * bw, d_bulbo + 2 * bw),
                )
                Color(0.95, 0.96, 0.98, 1.0)
                RoundedRectangle(
                    pos=(cx - w_tubo * 0.5, y_base + w_tubo * 0.5),
                    size=(w_tubo, h - w_tubo * 0.5),
                    radius=[w_tubo * 0.5],
                )
                Ellipse(pos=(cx - d_bulbo * 0.5, y_base), size=(d_bulbo, d_bulbo))

                Color(0.94, 0.18, 0.16, 1.0)
                d_inner = d_bulbo * 0.74
                Ellipse(
                    pos=(cx - d_inner * 0.5, y_base + (d_bulbo - d_inner) * 0.5),
                    size=(d_inner, d_inner),
                )
                RoundedRectangle(
                    pos=(cx - w_col * 0.5, y_base + d_bulbo * 0.45),
                    size=(w_col, h * 0.60),
                    radius=[w_col * 0.5],
                )
                Color(1.0, 1.0, 1.0, 0.55)
                Ellipse(
                    pos=(cx - d_inner * 0.28, y_base + d_bulbo * 0.52),
                    size=(d_inner * 0.22, d_inner * 0.22),
                )
                Color(0.32, 0.34, 0.40, 0.85)
                for i in range(4):
                    yt = y_base + d_bulbo * 1.15 + i * (h * 0.13)
                    Line(
                        points=[cx + w_tubo * 0.18, yt, cx + w_tubo * 0.46, yt],
                        width=max(1.2, bw * 0.55),
                        cap="round",
                    )

    class FumettoClick(Label):
        """Compare solo quando l'utente clicca la rana e sparisce da solo dopo 4 secondi."""

        def __init__(self, **kwargs):
            super().__init__(
                text="",
                font_size="16sp",
                bold=True,
                color=(1, 1, 1, 1),
                halign="center",
                valign="middle",
                opacity=0.0,
                **kwargs,
            )
            with self.canvas.before:
                self._c_bg = Color(0.12, 0.16, 0.14, 0.92)
                self._bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[18])
            self.bind(pos=self._aggiorna_bg, size=self._aggiorna_bg)

        def _aggiorna_bg(self, *args) -> None:
            self._bg.pos = self.pos
            self._bg.size = self.size
            self.text_size = (max(20, self.width - 24), self.height)

    class SmileApp(App):
        def build(self):
            self.title = "Smile"
            os.makedirs(ASSETS_DIR, exist_ok=True)

            self.lettore = LettoreTelemetriaAndroid()
            self.fg_android = GestoreForegroundAndroid()
            self.ultimo_stato: Optional[StatoVisivoSmile] = None
            self._evento_nascondi_fumetto = None

            self.root_layout = FloatLayout()

            # Tutti i widget usano size_hint=(None, None): posizionamento 100% deterministico
            self.pallina = PallinaIndicatore(size_hint=(None, None))
            self.rana = RanaCliccabile(on_tap=self.on_click_rana, size_hint=(None, None))
            self.termometro = TermometroIndicatore(size_hint=(None, None))
            self.fumetto = FumettoClick(size_hint=(None, None))

            self.root_layout.add_widget(self.pallina)
            self.root_layout.add_widget(self.rana)
            self.root_layout.add_widget(self.termometro)
            self.root_layout.add_widget(self.fumetto)

            # Aggancio diretto a root_layout e Window per assorbire resize/tastiera Pydroid
            self.root_layout.bind(pos=self._aggiorna_geometria_layout, size=self._aggiorna_geometria_layout)
            Window.bind(size=self._aggiorna_geometria_layout)

            self.aggiorna_telemetria(0)
            Clock.schedule_once(self._aggiorna_geometria_layout, 0.05)
            Clock.schedule_once(self._aggiorna_geometria_layout, 0.35)
            Clock.schedule_interval(self.aggiorna_telemetria, INTERVALLO_POLLING_SEC)
            return self.root_layout

        def _aggiorna_geometria_layout(self, *args) -> None:
            rx, ry = self.root_layout.pos
            rw, rh = self.root_layout.size
            if rw < 10 or rh < 10:
                return

            # 1. Pallina ancorata in alto a destra (sotto la status bar)
            d_pallina = dp(34)
            pad_x = max(dp(16), rw * 0.05)
            pad_top = max(dp(24), rh * 0.04)
            self.pallina.size = (d_pallina, d_pallina)
            self.pallina.pos = (rx + rw - d_pallina - pad_x, ry + rh - d_pallina - pad_top)

            # 2. Rana centrata (si sposta a sinistra solo quando compare il termometro)
            mostra_term = self.ultimo_stato.mostra_termometro if self.ultimo_stato is not None else False
            lato_rana = min(rw * 0.68, rh * 0.46)
            cx_rana = rx + rw * (0.41 if mostra_term else 0.50)
            cy_rana = ry + rh * 0.54
            self.rana.size = (lato_rana, lato_rana)
            self.rana.pos = (cx_rana - lato_rana * 0.5, cy_rana - lato_rana * 0.5)

            # 3. Termometro affiancato a destra della rana
            w_term = min(rw * 0.18, lato_rana * 0.34)
            h_term = lato_rana * 0.68
            cx_term = rx + rw * 0.83
            self.termometro.size = (w_term, h_term)
            self.termometro.pos = (cx_term - w_term * 0.5, cy_rana - h_term * 0.5)

            # 4. Fumetto centrato in basso
            w_fum = rw * 0.86
            h_fum = max(dp(64), rh * 0.13)
            self.fumetto.size = (w_fum, h_fum)
            self.fumetto.pos = (rx + (rw - w_fum) * 0.5, ry + rh * 0.09)

        def aggiorna_telemetria(self, dt) -> None:
            telemetria = self.lettore.leggi()
            stato = MotoreSmile.valuta(telemetria)
            cambiato_termometro = (
                self.ultimo_stato is None
                or self.ultimo_stato.mostra_termometro != stato.mostra_termometro
            )
            self.ultimo_stato = stato

            if cambiato_termometro:
                self._aggiorna_geometria_layout()

            self.pallina.imposta_colore(stato.colore_pallina_rgba)
            self.rana.aggiorna_visual(stato.file_rana, stato.chiave_rana, stato.temp_alta)
            self.termometro.imposta_stato(stato.mostra_termometro, stato.file_termometro)
            self.fg_android.aggiorna_pallina(stato)

            if self.fumetto.opacity > 0.0:
                self.fumetto.text = stato.messaggio_click

        def on_click_rana(self, instance) -> None:
            if self.ultimo_stato is None:
                self.aggiorna_telemetria(0)
            if self.ultimo_stato is None:
                return

            if self._evento_nascondi_fumetto is not None:
                self._evento_nascondi_fumetto.cancel()

            if self.fumetto.opacity > 0.0:
                self.fumetto.opacity = 0.0
                return

            self.fumetto.text = self.ultimo_stato.messaggio_click
            self.fumetto.opacity = 1.0
            self._evento_nascondi_fumetto = Clock.schedule_once(
                self._nascondi_fumetto,
                DURATA_FUMETTO_CLICK_SEC,
            )

        def _nascondi_fumetto(self, dt) -> None:
            self.fumetto.opacity = 0.0

        def on_pause(self) -> bool:
            return True

        def on_stop(self) -> None:
            self.fg_android.chiudi()

    return SmileApp()


# =============================================================================
# 6. SUITE DI TEST AUTOMATICI (Eseguire con: python main.py --test)
# =============================================================================
class TestSmileEngine(unittest.TestCase):
    def test_01_fasce_batteria_scarica(self):
        casi = [
            (100, "verde", "Batteria in scarica"),
            (76, "verde", "Batteria in scarica"),
            (75, "viola", "Batteria in scarica"),
            (56, "viola", "Batteria in scarica"),
            (55, "arancione", "Batteria in scarica"),
            (31, "arancione", "Batteria in scarica"),
            (30, "gialla", "Batteria in scarica"),
            (16, "gialla", "Batteria in scarica"),
            (15, "rossa", "Mettere subito in carica!"),
            (1, "rossa", "Mettere subito in carica!"),
        ]
        for pct, colore_atteso, testo_atteso in casi:
            t = TelemetriaTelefono(percentuale=pct, temp_tel=34.0, in_carica=False, tipo_alimentazione="NESSUNA")
            stato = MotoreSmile.valuta(t)
            self.assertEqual(stato.chiave_rana, colore_atteso, f"Fallito per {pct}%")
            self.assertEqual(stato.chiave_pallina, colore_atteso, f"Pallina errata per {pct}%")
            self.assertFalse(stato.mostra_termometro)
            self.assertFalse(stato.temp_alta)
            self.assertIn(testo_atteso, stato.messaggio_click)
            self.assertTrue(stato.file_rana.endswith(f"rana_{colore_atteso}.png"))

    def test_02_soglia_temperatura_39_gradi(self):
        t_ok = TelemetriaTelefono(percentuale=80, temp_tel=39.0, in_carica=False, tipo_alimentazione="NESSUNA")
        stato_ok = MotoreSmile.valuta(t_ok)
        self.assertFalse(stato_ok.mostra_termometro)
        self.assertFalse(stato_ok.temp_alta)

        t_alta = TelemetriaTelefono(percentuale=80, temp_tel=39.1, in_carica=False, tipo_alimentazione="NESSUNA")
        stato_alta = MotoreSmile.valuta(t_alta)
        self.assertTrue(stato_alta.mostra_termometro)
        self.assertTrue(stato_alta.temp_alta)
        self.assertEqual(stato_alta.chiave_rana, "verde")
        self.assertIn("Temp/Tel: 39.1°C (ALTA)", stato_alta.messaggio_click)

    def test_03_in_carica_ac_rana_multicolore_e_termometro(self):
        t_ac = TelemetriaTelefono(percentuale=42, temp_tel=35.2, in_carica=True, tipo_alimentazione="AC")
        stato = MotoreSmile.valuta(t_ac)
        self.assertEqual(stato.chiave_rana, "multicolore")
        self.assertTrue(stato.file_rana.endswith("rana_multicolore.png"))
        self.assertEqual(stato.chiave_pallina, "arancione")
        self.assertTrue(stato.mostra_termometro)
        self.assertFalse(stato.temp_alta)
        self.assertIn("Batteria in carica (AC)", stato.messaggio_click)

    def test_04_clamp_valori_anomali(self):
        t_low = TelemetriaTelefono(percentuale=-10, temp_tel=25.0, in_carica=False, tipo_alimentazione="NESSUNA")
        t_high = TelemetriaTelefono(percentuale=150, temp_tel=25.0, in_carica=False, tipo_alimentazione="NESSUNA")
        self.assertEqual(MotoreSmile.valuta(t_low).chiave_rana, "rossa")
        self.assertEqual(MotoreSmile.valuta(t_high).chiave_rana, "verde")

    def test_05_palette_e_gestore_foreground_sicuro(self):
        chiavi_richieste = {"verde", "viola", "arancione", "gialla", "rossa", "multicolore"}
        self.assertEqual(set(PALETTE_RANA.keys()), chiavi_richieste)
        for chiave, pal in PALETTE_RANA.items():
            for campo in ("corpo", "zampe", "bordo", "pancia", "guancia", "espressione"):
                self.assertIn(campo, pal, f"Campo mancante '{campo}' in {chiave}")

        fg = GestoreForegroundAndroid()
        fg.chiudi()
        self.assertIsInstance(fg._attivo, bool)
        self.assertIsInstance(fg._servizio_apk_attivo, bool)


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.argv.remove("--test")
        unittest.main()
    else:
        crea_app_kivy().run()
