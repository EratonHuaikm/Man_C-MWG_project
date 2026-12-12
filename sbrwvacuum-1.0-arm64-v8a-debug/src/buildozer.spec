[app]
android.ndk = 28c
android.build_tools_version = 34.0.0
title = SBRW Vacuum
package.name = sbrwvacuum
package.domain = org.sbrw

source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 1.0

# Tutte le dipendenze necessarie per main.py (UI Kivy + ADB pure-Python + Android JNI)
requirements = python3,kivy,android,pyjnius,adb-shell,rsa,pyasn1

icon.filename = %(source.dir)s/icon.png
orientation = portrait
fullscreen = 0

# Permessi Android (INTERNET serve anche per il socket locale 127.0.0.1:5555)
android.permissions = INTERNET,READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE

android.api = 33
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True
android.allow_backup = True
android.release_artifact = apk
android.debug_artifact = apk

[buildozer]
log_level = 2
warn_on_root = 0
