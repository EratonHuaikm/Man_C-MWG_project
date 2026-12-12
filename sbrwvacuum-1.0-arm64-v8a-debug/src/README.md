<p align="center">
  <img src="1000100905.png" alt="AI-KM Logo" width="180" />
  <br /><br />
  <img src="1000100907.png" alt="SBRW VACUUM - Selezione modalità di bonifica" width="280" />
</p>

# SBRW VACUUM (`sbrwvacuum` v1.0) — Documentazione Tecnica, Verità Operativa e Sigillo SHA-256

**Data di verifica:** 12 dicembre 2026 (22:05 CET)  
**Target:** Android `arm64-v8a` (API Target `33` | Min/NDK API `24`)  
**Progetto:** AI-KM / SBRW-GE (Free World)

---

## 1. Integrità e Checksum SHA-256

Tutti i digest sono stati calcolati in modalità binaria pura (`64 KiB` streaming) e validati bit-a-bit rispetto al binario Linux `sha256sum`.

| File | Dimensione (byte) | SHA-256 |
| :--- | ---: | :--- |
| `bin/sbrwvacuum-1.0-arm64-v8a-debug.apk` | 21.917.209 | `a4c9ff3e9bd4363b8f27485a6e16f3d620289358cd32b2cb7015042ed1a07ded` |
| `buildozer.spec` | 822 | `88e250f4ae2374b418868c0619c6ff1fe2c9d82eb4659ef988fd5350b546e724` |
| `main.py` | 45.131 | `694b5205981398de8641534954c45563066666fac731af6b8af61504b710fdb3` |
| `icon.png` | 150.005 | `f19481e4778bbaa905e5b47e24b6e8c5b7ecfee5dc2dbde387f10883f9083467` |
| **Bundle composito** (`apk+buildozer.spec+main.py+icon.png`) | — | `cfaf04b7798001307d9f5fbf3ae621cf6bf0981e8be87344db1a6d206883f977` |

### Verifica locale rapida (Linux / macOS / Termux)

```bash
sha256sum bin/sbrwvacuum-1.0-arm64-v8a-debug.apk buildozer.spec main.py icon.png
```

## 2. Architettura di Compilazione e Dipendenze

L'applicazione è compilata con Buildozer / python-for-android (bootstrap sdl2) senza dipendenze native Rust/OpenSSL per la generazione delle chiavi ADB:

* Runtime integrato: Python 3.14.2 (arm64-v8a), Android NDK r28c
* Framework UI e bridge Android: Kivy 2.3.1, pyjnius 1.7.0, SDL2 2.30.11, OpenSSL 3.3.1, SQLite 3.50.4
* Stack ADB 100% Pure-Python: adb-shell 0.4.4, rsa 4.9.1, pyasn1 0.6.5 (nessuna dipendenza da cryptography)

## 3. Funzioni Principali

### A. Modalità BONIFICA ADB PROFONDA (Gateway locale 127.0.0.1:5555)

Opera collegandosi direttamente al demone locale adbd del dispositivo sulla porta TCP 5555 attivata via USB da PC (adb tcpip 5555), senza utilizzare Wi-Fi né Debug Wireless.

* Probe TCP locale: verifica l'apertura della porta 127.0.0.1:5555 (timeout 1.5 s, pausa di stabilizzazione 150 ms prima dell'handshake ADB).
* Generazione/caricamento chiavi RSA locali: se adbkey e adbkey.pub non esistono, vengono generati localmente in puro Python e caricati da PythonRSASigner.
* Aggancio sessione ADB: connessione tramite AdbDeviceTcp("127.0.0.1", 5555) con timeout 8.0 s.
* Sequenza operativa eseguita via shell ADB:
  * [OK:ADB] Trim Cache Sistema
  * [OK:ADB] Chiusura Processi Background
  * [OK:ADB] Pulizia Cache Esterne App
  * [OK:ADB] Avvio Ottimizzazione ART (BG)
* Telemetria finale: lettura reale di Storage e RAM prima/dopo la sessione con calcolo di Delta Storage e Delta RAM.

### B. Modalità BONIFICA NORMALE (xADB) (Senza ADB)

Opera interamente nello spazio utente locale senza richiedere la porta 5555 attiva né privilegi di shell ADB.

* [OK:LOCAL] Cache app bonificata — rimozione dei file nella cache locale accessibile.
* [OK:LOCAL] Cache miniature pulita — rimozione delle miniature temporanee accessibili.
* [OK:LOCAL] File temporanei rimossi — pulizia dei file temporanei locali.
* [OK:LOCAL] Garbage Collector locale completato — rilascio memoria Python/locale.
* Telemetria finale: conteggio effettivo dei file rimossi, MB liberati e Delta Storage misurato.

## 4. La Verità Oggettiva di Come Funziona

Nessuna magia, nessun exploit e nessuna metrica gonfiata. Questa è la meccanica reale del software:

### 1. Nessun root, nessun Wi-Fi, nessun bypass di sicurezza

* Android non permette a una normale app di elevarsi a uid 2000 (shell ADB) autonomamente.
* L'utente attiva esplicitamente il demone locale dal proprio PC via cavo USB con adb tcpip 5555.
* L'app si collega al loopback locale 127.0.0.1:5555 (traffico che non esce mai dal telefono) e presenta una chiave RSA valida: al primo accesso è comunque Android a mostrare il popup nativo di autorizzazione ("Consenti debug USB?").
* Al riavvio dello smartphone, Android chiude automaticamente la porta TCP 5555 per sicurezza; per riusare la modalità ADB profonda va riattivata via USB da PC.

### 2. Come funziona l'autenticazione RSA senza cryptography

* Il modulo adb_shell.auth.keygen standard fallisce su Android/Buildozer se manca cryptography (che richiede compilazione Rust/OpenSSL).
* In main.py, _pure_python_adb_keygen sostituisce completamente keygen usando solo rsa, pyasn1 e stdlib:
  * Genera una coppia RSA 2048-bit (e = 65537).
  * Costruisce la struct binaria AOSP RSAPublicKey esatta da 524 byte.

### 3. Limiti reali tra modalità ADB e modalità xADB

* Con ADB (uid 2000): l'app può delegare al sistema operativo operazioni di manutenzione di livello shell (trim cache globale, chiusura processi background, pulizia cache esterne, trigger ottimizzazione ART in background). Non tocca partizioni protette di sistema, non richiede root e non elimina file personali dell'utente.
* Senza ADB (xADB): l'app resta confinata nella sandbox Android. Può ripulire solo le directory accessibili dai permessi utente dell'app e forzare il Garbage Collector interno; non può terminare app di terze parti né svuotare cache protette di sistema.

Un Delta Storage leggermente negativo non è un errore dell'app: indica che Android stava scrivendo in background (log di sistema, database SQLite, cache di rete o indicizzazioni) durante i 2–3 secondi della scansione mentre le cache bersaglio risultavano già pulite. L'app riporta il valore reale del filesystem senza mascherarlo né simularlo.

## 5. Licenza Free World e Dichiarazione di Responsabilità (AI-KM)

AI-KM / SBRW-GE è un progetto Free World.

* Chiunque può studiare, sviluppare o migliorare il sistema e il programma nel rispetto dello spirito Free World.
* Nessuno può appropriarsi del progetto, copiarlo per scopi commerciali di rivendita o brevettarlo.
* Esclusione di responsabilità: lo Sviluppatore/Ideatore e il progetto AI-KM non sono responsabili per alcun malfunzionamento del sistema o del programma, né per eventuali cause o danni diretti o indiretti a persone, dispositivi, dati o cose derivanti dall'uso o dalla modifica del software. Chiunque utilizzi il software lo fa sotto la propria responsabilità e deve impiegarlo correttamente.

Make World Green 🌍

