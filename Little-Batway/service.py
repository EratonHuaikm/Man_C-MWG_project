import time
from jnius import autoclass

PythonService = autoclass("org.kivy.android.PythonService")
Context = autoclass("android.content.Context")
Intent = autoclass("android.content.Intent")
IntentFilter = autoclass("android.content.IntentFilter")
BatteryManager = autoclass("android.os.BatteryManager")
NotificationManager = autoclass("android.app.NotificationManager")
NotificationChannel = autoclass("android.app.NotificationChannel")
NotificationBuilder = autoclass("android.app.Notification$Builder")
Color = autoclass("android.graphics.Color")
BuildVersion = autoclass("android.os.Build$VERSION")

CHANNEL_ID = "smile_fg_channel"
NOTIF_ID = 1
SOGLIA_CALDO_C = 39.0


def colore_per_fascia(pct: int, in_carica: bool):
    if in_carica:
        return Color.rgb(46, 199, 224)
    if pct >= 76:
        return Color.rgb(46, 204, 89)
    if pct >= 56:
        return Color.rgb(148, 71, 219)
    if pct >= 31:
        return Color.rgb(245, 133, 25)
    if pct >= 16:
        return Color.rgb(242, 214, 36)
    return Color.rgb(230, 41, 41)


def leggi_batteria(service):
    filtro = IntentFilter(Intent.ACTION_BATTERY_CHANGED)
    intent = service.registerReceiver(None, filtro)
    if intent is None:
        return None

    level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
    scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
    temp_decimi = intent.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0)
    status = intent.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
    plugged = intent.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0)

    pct = max(0, min(100, int(round((level * 100.0) / max(1, scale))))) if level >= 0 else 0
    temp_c = round(float(temp_decimi) / 10.0, 1)
    in_carica = plugged > 0 or status == BatteryManager.BATTERY_STATUS_CHARGING

    if plugged == BatteryManager.BATTERY_PLUGGED_AC:
        tipo = "AC"
    elif plugged == BatteryManager.BATTERY_PLUGGED_USB:
        tipo = "USB"
    elif in_carica:
        tipo = "Carica"
    else:
        tipo = "Scarica"

    return pct, temp_c, in_carica, tipo


def main():
    service = PythonService.mService
    if service is None:
        return

    service.setAutoRestartService(True)
    notif_mgr = service.getSystemService(Context.NOTIFICATION_SERVICE)
    icon_id = service.getApplicationInfo().icon

    if BuildVersion.SDK_INT >= 26:
        canale = NotificationChannel(
            CHANNEL_ID,
            "Smile Stato Batteria",
            NotificationManager.IMPORTANCE_LOW,
        )
        canale.setSound(None, None)
        notif_mgr.createNotificationChannel(canale)

    ultimo_stato = None
    primo_avvio = True

    while True:
        try:
            dato = leggi_batteria(service)
            if dato is not None:
                pct, temp_c, in_carica, tipo = dato
                caldo = temp_c > SOGLIA_CALDO_C
                stato_corrente = (pct, in_carica, caldo, tipo)

                if stato_corrente != ultimo_stato:
                    ultimo_stato = stato_corrente
                    if in_carica:
                        titolo = f"Smile • In carica ({tipo}) {pct}%"
                    elif pct <= 15:
                        titolo = f"Smile • Mettere subito in carica! ({pct}%)"
                    else:
                        titolo = f"Smile • Batteria in scarica ({pct}%)"

                    testo = f"Temp/Tel: {temp_c:.1f}°C" + (" (ALTA)" if caldo else "")

                    builder = (
                        NotificationBuilder(service, CHANNEL_ID)
                        if BuildVersion.SDK_INT >= 26
                        else NotificationBuilder(service)
                    )
                    builder.setSmallIcon(icon_id)
                    builder.setColor(colore_per_fascia(pct, in_carica))
                    builder.setContentTitle(titolo)
                    builder.setContentText(testo)
                    builder.setOngoing(True)
                    builder.setOnlyAlertOnce(True)
                    notif = builder.build()

                    if primo_avvio:
                        try:
                            service.startForeground(NOTIF_ID, notif)
                        except Exception:
                            notif_mgr.notify(NOTIF_ID, notif)
                        primo_avvio = False
                    else:
                        notif_mgr.notify(NOTIF_ID, notif)
        except Exception as exc:
            print(f"[SMILE-SERVICE] Errore ciclo: {exc}")

        time.sleep(15)


if __name__ == "__main__":
    main()
