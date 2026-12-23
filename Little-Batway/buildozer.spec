[app]
title = Smile
package.name = smile
package.domain = org.sbrwge

source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 1.0.0
android.numeric_version = 1

# Un solo PNG per icona launcher e schermata di apertura
icon.filename = %(source.dir)s/icona.png
presplash.filename = %(source.dir)s/icona.png
android.presplash_color = #0F1412

# Dipendenze leggere (zero permesso INTERNET)
requirements = python3,kivy,pyjnius,charset-normalizer==3.3.2

# Servizio foreground separato dall'interfaccia grafica
services = SmileService:service.py:foreground

orientation = portrait
fullscreen = 0

# Configurazione Release per Google Play Store
android.release_artifact = aab
android.debug_artifact = apk
android.permissions = FOREGROUND_SERVICE, FOREGROUND_SERVICE_SPECIAL_USE, POST_NOTIFICATIONS, WAKE_LOCK
android.api = 35
android.build_tools = 35.0.0
android.minapi = 24
android.ndk = 27c
android.accept_sdk_license = True

# 64-bit obbligatorio per Play Store + 32-bit per telefoni datati
android.archs = arm64-v8a,armeabi-v7a
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 0
