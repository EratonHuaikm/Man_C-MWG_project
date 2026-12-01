# =====================================================================
# STRONG-Browser v1.1.0 — Configurazione Deterministica Android APK Release
# [FREE WORLD & DISCLAIMER]
# Progetto Free World AI-KM / SBRW-GE (GNU GPLv3). Fornito "AS IS":
# nessuna responsabilità per malfunzionamenti o danni a persone/cose.
# =====================================================================

[app]
android.add_compile_options = "sourceCompatibility = 1.8", "targetCompatibility = 1.8"
title = STRONG-Browser
package.name = strongbrowser
package.domain = org.sbrwge
version = 1.1.1

source.dir = .
# Esclude 'so' e 'java' dal bundle Python: previene Split-Brain SELinux e bloat APK
source.include_exts = py,png,jpg,kv
source.exclude_dirs = tests,bin,venv,cpp,.git,__pycache__,sample_data,java_src

# Asset grafici ufficiali (icon.png 512x512 RGBA nella radice del progetto)
icon.filename = %(source.dir)s/icon.png
presplash.filename = %(source.dir)s/icon.png

# Toolchain deterministica certificata + certifi (Root CA per Threat Intel HTTPS su Android)
requirements = hostpython3==3.11.9,python3==3.11.9,kivy==2.3.0,pyjnius==1.6.1,openssl,certifi

orientation = portrait
fullscreen = 0

# Permessi minimi assoluti: NESSUN GPS, NESSUN ACCOUNT GOOGLE, NESSUN ACCESSO STORAGE
android.permissions = INTERNET,ACCESS_NETWORK_STATE

# Hardening Privacy Manifest: impedisce backup automatico su Google Drive / ADB
android.allow_backup = False

android.api = 34
android.minapi = 24
android.ndk = 25b
android.ndk_api = 24
android.archs = arm64-v8a

# Compila StrongBrowserEngine.java nel DEX e impacchetta libstrong_shield.so SOLO in nativeLibraryDir
android.add_src = java_src
android.add_libs_arm64_v8a = libstrong_shield.so

android.accept_sdk_license = True
android.enable_androidx = True
android.debug_artifact = apk
android.release_artifact = apk
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 0
