# STRONG-Browser v1.1.1

**IP-Only Shield + Real-Time Threat Intelligence + C++17 Lock-Free Core per Android (`arm64-v8a`)**

![License: GNU GPLv3](https://img.shields.io/badge/License-GNU%20GPLv3-00f28c?style=flat-square)
![Platform: Android API 24-34](https://img.shields.io/badge/Android-API%2024--34%20(arm64--v8a)-0a191f?style=flat-square)
![Core: C++17 Lock-Free](https://img.shields.io/badge/Core-C%2B%2B17%20Static%20STL-00f28c?style=flat-square)
![UI: Kivy + Hardened WebView](https://img.shields.io/badge/Engine-Hardened%20WebView%20%2B%20JNI-0a191f?style=flat-square)

---

## Presentazione

**STRONG-Browser** è un browser Android minimalista, trasparente e orientato alla sovranità digitale, progettato nell'ambito del progetto **Free World AI-KM / SBRW-GE**.

A differenza dei browser commerciali — spesso legati a profili cloud, telemetria integrata, cache persistenti e permessi superflui — STRONG-Browser implementa una **sandbox locale blindata** che:
* intercetta e blocca malware, domini di phishing, server Botnet C2, ad network e tracker **prima dell'apertura del socket di rete**, direttamente in **C++17** sul thread I/O della WebView (zero overhead Python/GIL);
* ripulisce automaticamente gli URL dai parametri di tracciamento (`utm_*`, `fbclid`, `gclid`, `ei`, `ved`, ecc.) e applica una allowlist stretta sugli schemi URI;
* maschera i principali vettori di fingerprinting di base e isola il dispositivo da sensori, filesystem locale e cookie di terze parti;
* azzera istantaneamente l'intera sessione utente (cookie, DOM storage, cache, cronologia e contatori) con un singolo tocco tramite **PANIC WIPE**, preservando in RAM le liste difensive di Threat Intelligence.

> **Nota di trasparenza:** STRONG-Browser è uno scudo locale (**IP-Only Shield**), **non** è una VPN né una rete Tor. Per l'analisi esatta di ciò che i siti vedono e di ciò che viene bloccato, consulta la sezione [Modello di Minaccia e Visibilità](#modello-di-minaccia-e-visibilità-cosa-vedono-google-e-i-siti).

---

## Architettura a 3 Livelli

```text
+-----------------------------------------------------------------------+
|  1. UI & ORCHESTRATOR — main.py (Python / Kivy Cyber-Green Shell)     |
|     • Barra indirizzi con Allowlist URI stretta & upgrade HTTPS       |
|     • ThreatIntelManager (TLS >= 1.2 certifi, SHA-256, TTL 12h)       |
|     • Telemetria live via ctypes (stessa istanza RAM del core C++17)  |
+-----------------------------------+-----------------------------------+
                                    | PyJNIus / ctypes (C ABI)
+-----------------------------------v-----------------------------------+
|  2. HARDENED ENGINE — StrongBrowserEngine.java (Android WebView)      |
|     • shouldInterceptRequest() -> chiamata JNI diretta (Zero GIL)     |
|     • Pagina offline 403 su Main-Frame / risposta 204 su sub-risorse  |
|     • Anti-Fingerprint JS stealth (Symbol non-enumerabile)            |
|     • Frozen Chrome UA, 0 cache disco, 0 3rd-party cookies, PanicWipe |
+-----------------------------------+-----------------------------------+
                                    | JNI diretto (libstrong_shield.so)
+-----------------------------------v-----------------------------------+
|  3. NATIVE CORE — strong_shield_core.cpp (C++17, STL Statica)         |
|     • Dual ABI: 7 simboli C ABI (ctypes) + 3 simboli JNI (Java)       |
|     • Lookup suffisso dominio O(k) + scansione beacon zero-allocation |
|     • Contatori atomici lock-free + shared_mutex con swap atomico     |
|     • Bulk Loader bounded anti-OOM + Whitelist anti-poisoning         |
+-----------------------------------------------------------------------+
```

### Componenti chiave

* **Core C++17 (`strong_shield_core.cpp` → `libstrong_shield.so`):**
  * Compilato con `-static-libstdc++` (nessuna dipendenza esterna da `libc++_shared.so`) e impacchettato esclusivamente in `lib/arm64-v8a/` nel pieno rispetto di SELinux (nessuna copia duplicata in `assets/`).
  * Barriere `noexcept` su tutti gli ingressi C/JNI e guardia RAII `JniUtfGuard` per evitare memory leak o crash nativi.
  * Whitelist integrata anti-avvelenamento dei feed esterni (`google.com`, `gstatic.com`, `github.com`, ecc.) per prevenire falsi positivi e DoS auto-inflitti.
* **WebView Android Blindata (`StrongBrowserEngine.java`):**
  * `setWebContentsDebuggingEnabled(false)`, `LOAD_NO_CACHE`, `MIXED_CONTENT_NEVER_ALLOW`, `setSafeBrowsingEnabled(false)` (nessun invio hash URL a Google Safe Browsing).
  * Accesso bloccato a `file://`, `content://`, `javascript:`, `intent://`, geolocalizzazione, fotocamera, microfono, MIDI e DRM/EME.
  * Gestione `onRenderProcessGone` per il ripristino automatico del renderer senza crash dell'app.
  * Certificati SSL invalidi rifiutati senza eccezioni (`handler.cancel()`).
* **Real-Time Threat Intelligence (`ThreatIntelManager` in `main.py`):**
  * Aggiornamento automatico asincrono via HTTPS (TLS ≥ 1.2 con Root CA `certifi`, blocco downgrade redirect HTTPS → HTTP e blocco SSRF).
  * Feed open-source key-free integrati: **HaGeZi Threat Intelligence Feeds (Mini)** e **Phishing Army**.
  * Supporto opzionale a **Abuse.ch URLhaus** tramite chiave personale dell'utente (`STRONG_ABUSECH_AUTH_KEY` o file `abusech_auth_key.txt` nello storage privato dell'app).
  * Scrittura atomica su disco (`.tmp` → `fsync` → `os.replace`) con verifica crittografica **SHA-256** e protezione contro clock skew (TTL 12 ore).

---

## Modello di Minaccia e Visibilità (Cosa vedono Google e i siti)

Nessun browser garantisce anonimato totale al 100%. Questa tabella documenta con precisione ingegneristica cosa è visibile e cosa viene neutralizzato dal codice di STRONG-Browser v1.1.1:

| Dato / Vettore | Visibile a Google / Siti? | Comportamento tecnico reale |
| :--- | :--- | :--- |
| **Indirizzo IP pubblico** | **Sì** | Viene visto l'IP del tuo operatore mobile o Wi-Fi (gestore e zona indicativa). Necessario per il routing di rete in assenza di VPN o Tor. |
| **IP locale (rete Wi-Fi interna)** | **No** | `RTCPeerConnection` e `webkitRTCPeerConnection` sono disattivati: nessun leak WebRTC dell'IP privato. |
| **Modello esatto dello smartphone** | **No (da User-Agent)** | Mascherato con User-Agent congelato (`Android 14; K`, `Chrome/131.0.0.0`). |
| **RAM, core CPU, batteria e sensori** | **No** | `deviceMemory` e `hardwareConcurrency` fissati a `8`; `getBattery`, `deviceorientation` e `devicemotion` bloccati. |
| **GPS, Camera, Microfono, File, Account** | **No** | Permessi assenti dal Manifest Android (`INTERNET` e `ACCESS_NETWORK_STATE` unici permessi richiesti); prompt negati a livello WebView. |
| **Tracker, Ad, Pixel e parametri spia** | **Bloccati** | Oltre 147.000 domini + regole interne (`doubleclick.net`, `google-analytics.com`, ecc.) fermati in C++17 prima del socket; `navigator.sendBeacon` neutralizzato; parametri `utm_*`, `fbclid`, `gclid`, `ei`, `ved`, ecc. rimossi. |
| **Cookie di terze parti (cross-site)** | **No** | Disattivati nativamente (`setAcceptThirdPartyCookies(false)`). |
| **Cookie della sessione corrente (1st-party)** | **Sì (temporanei)** | Attivi solo durante la sessione per il funzionamento dei siti; distrutti da `PANIC WIPE` o alla chiusura dell'app. Effettuando login su un account, l'identità è nota tramite l'account stesso. |
| **Dimensione schermo, lingua, fuso orario** | **Sì** | Esposti dal viewport della WebView, dagli header di lingua e dall'orologio di sistema. |
| **Canvas / WebGL / TLS Fingerprint** | **Sì (avanzato)** | Non alterati dal browser; possono comunque identificare il profilo WebView/GPU a livello avanzato. |

### Confine tra Browser e Sistema Operativo

Tutto ciò che avviene **all'interno** di STRONG-Browser rimane isolato nella sua sandbox senza cache su disco e con `android:allowBackup="false"` (nessun backup automatico su Google Drive o ADB). Tutto ciò che opera **fuori** dal browser sul telefono (Google Play Services, DNS dell'operatore, altre app di sistema) rimane di competenza del sistema operativo Android.

---

## Metriche Verificate (Audit APK + Test su Hardware Reale)

Tutti i risultati riportati sono stati verificati su build deterministica (`bin/strongbrowser-1.1.1-arm64-v8a-debug.apk`, 21 MB) e su dispositivo fisico Android `arm64-v8a`:

* **Integrità e Firma APK:** archivio ZIP integro, firma verificata tramite `apksigner`.
* **Hardening Manifest (`aapt2`):** solo `INTERNET` e `ACCESS_NETWORK_STATE`; zero permessi sensibili; `android:allowBackup="false"`.
* **ABI Nativa & Bytecode:** `lib/arm64-v8a/libstrong_shield.so` AArch64 con 10/10 simboli esportati (7 C ABI + 3 JNI), zero dipendenza da `libc++_shared.so`, zero copie duplicate in `assets/`; classe `StrongBrowserEngine` verificata nei DEX.
* **Bundle TLS Android:** `certifi/cacert.pem` impacchettato e funzionante in `libpybundle.so`.
* **Threat Intelligence Live:** `147.091` regole attive in RAM (`~147.1k` in telemetria), sincronizzazione iniziale in `~1,53 s`.
* **Latenza Motore C++17:** **`3,17 µs/richiesta`** di media su dizionario live pieno (20.000 richieste di benchmark).
* **Collaudo sul campo Android:**
  * Barra telemetria live attiva in modalità `[C++17]` (condivisione RAM verificata tra JNI e Python).
  * Blocco Main-Frame 403 certificato su `https://doubleclick.net/` con incremento immediato di `BLK`.
  * Sanitizzazione URL attiva in tempo reale con incremento di `URL`.
  * `PANIC WIPE` certificato: distruzione effettiva di cookie/storage/cronologia (riapparizione del consenso iniziale Google), reset dei contatori di sessione e mantenimento integro delle `147.1k` regole `TI`.

---

## Utilizzo e Barra di Telemetria

Nella parte inferiore del browser è sempre visibile la barra di stato in tempo reale:

```text
[C++17] BLK: 2 | REQ: 98 | URL: 1 | TI: 147.1k
```

* **`[C++17]`** — Motore nativo attivo (`[SAFE]` indica fallback Python senza `.so`).
* **`BLK`** — Numero di richieste (tracker, malware, phishing, beacon) bloccate nella sessione corrente.
* **`REQ`** — Numero totale di richieste ispezionate dal motore C++17 nella sessione.
* **`URL`** — Numero di URL ripuliti da parametri spia.
* **`TI`** — Regole di Threat Intelligence cariche in memoria (`SYNC` durante l'aggiornamento, conteggio compatto quando pronto).
* **`PANIC WIPE`** — Pulsante rosso in alto a destra: svuota cookie, WebStorage, cache, form data, cronologia e contatori di sessione, riportando il browser su una sessione pulita senza scaricare di nuovo le liste Threat Intel.

---

## Struttura del Repository

```text
.
├── main.py                                                 # UI Kivy, Bridge ctypes, ThreatIntelManager e suite --test
├── strong_shield_core.cpp                                  # Motore nativo C++17 (Dual ABI: C + JNI)
├── java_src/
│   └── org/sbrwge/strongbrowser/
│       └── StrongBrowserEngine.java                        # Android Hardened WebView Engine + JNI bridge
├── buildozer.spec                                          # Configurazione deterministica APK Android (arm64-v8a)
├── icon.png                                                # Icona & presplash ufficiale (PNG 512x512 RGBA)
├── SHA256SUMS.txt                                          # Impronte SHA-256 verificate dei sorgenti
└── README.md                                               # Documentazione tecnica e modello di minaccia
```

---

## Compilazione da Sorgente (Linux / Google Colab)

### Prerequisiti
* Linux x86_64 (es. Ubuntu 22.04/24.04 o Google Colab)
* OpenJDK 17 (`JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64`)
* Android NDK `r25b`
* Python 3 + `buildozer`, `Cython==3.0.11`, `certifi`, `pillow`
* Strumenti di build: `git`, `zip`, `unzip`, `autoconf`, `automake`, `libtool`, `pkg-config`, `cmake`, `lld`, `ccache`, `build-essential`

### 1. Test unitari host (Python + C++17)

```bash
g++ -std=c++17 -O3 -Wall -Wextra -shared -fPIC strong_shield_core.cpp -o libstrong_shield_host.so
python3 main.py --test
rm -f libstrong_shield_host.so
```

### 2. Cross-compilazione nativa `arm64-v8a` (STL Statica)

```bash
NDK_DIR="$HOME/.buildozer/android/platform/android-ndk-r25b"
"$NDK_DIR/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android24-clang++" \
    -std=c++17 -O3 -shared -fPIC -static-libstdc++ \
    strong_shield_core.cpp -o libstrong_shield.so
```

### 3. Build APK Android

```bash
buildozer -v android debug
```

L'APK compilato verrà generato in `bin/strongbrowser-1.1.1-arm64-v8a-debug.apk`.

---

## Checksum SHA-256 Verificati (STRONG-Browser v1.1.1)

| File | SHA-256 |
| :--- | :--- |
| `main.py` | `b8a55ad56ba8f8d31441d3085b0b82bd708540759d4b5144a25d7d14b426dd8a` |
| `strong_shield_core.cpp` | `6a0a00b7853edefcd13204cb3bac16e0a0f41c71262b63eb108f04d07d5e4d5a` |
| `java_src/org/sbrwge/strongbrowser/StrongBrowserEngine.java` | `545bfdcef444a1b3255e76bdc1078082936063e67855fd22d9f92a597b729c77` |
| `buildozer.spec` | `65b2eb50e047d6b891159de688cbbbdc3e9f7fea5706d60e58b3de441e7ac4ed` |
| `icon.png` | `43ca9accc78763d538d05b1d4ab4254f986540cb01b6034a2cd2c24f672eb3cb` |

Verifica rapida dei sorgenti dopo il clone:

```bash
sha256sum -c --strict SHA256SUMS.txt
```

L'impronta SHA-256 dell'APK compilato (`RELEASE_APK_SHA256.txt`) è allegata direttamente nella pagina **GitHub Releases** insieme a `strongbrowser-1.1.1-arm64-v8a-debug.apk`.

---

## Licenza, Progetto Free World & Disclaimer

**AI-KM / SBRW-GE STRONG-Browser** è un **progetto Free World** distribuito sotto licenza **GNU General Public License v3.0 (GNU GPLv3)**.

* Chiunque è libero di studiare, sviluppare, compilare o migliorare il sistema e il codice sorgente nel rispetto della licenza Free World / GNU GPLv3.
* **Guida per sviluppatori e utilizzatori:** in quanto progetto Free World, chiunque utilizzi, compili o modifichi questo software è tenuto a farlo in modo corretto, consapevole e conforme alle leggi vigenti.
* **Esclusione di responsabilità:** il software è fornito **"AS IS"**, senza alcuna garanzia esplicita o implicita. Lo sviluppatore/ideatore e il progetto **AI-KM** non sono in alcun modo responsabili per eventuali malfunzionamenti del sistema o del programma, né per danni diretti o indiretti a persone, dispositivi, dati o proprietà derivanti dall'uso o dalla modifica del software.
* Nessuno può appropriarsi, copiare a fini di rivendita proprietaria o brevettare un progetto Free World come AI-KM / STRONG-Browser.

---

**Make World Green 🌍**
