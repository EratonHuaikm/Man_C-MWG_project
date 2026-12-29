# Man_C-MWG Project — SBRW-GE / AI-KM Ecosystem

**Ecosistema software open-source GPLv3 per la distribuzione di applicazioni Android (`.apk`) — es. Little-Batway Ailu (offline battery monitor for kids / app batteria bambini, zero ads) — e software desktop Windows PC (`.exe`) — es. SEI_Vault_Suite.exe — con integrazione IoT, Digital Twin e test/simulazione su dispositivi reali.**

> **EN:** Open-source GPLv3 software ecosystem for distributing Android applications (`.apk`) — e.g., Little-Batway Ailu (offline battery monitor for kids, zero ads) — and Windows PC desktop software (`.exe`) — e.g., SEI_Vault_Suite.exe — with IoT integration, Digital Twin, and testing/simulation on real devices.

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Android APK: Available](https://img.shields.io/badge/Android%20APK-Available%20%7C%20Disponibili-3DDC84?logo=android&logoColor=white)](https://github.com/EratonHuaikm/Man_C-MWG_project/releases)
[![Windows EXE: Available](https://img.shields.io/badge/Windows%20EXE-Available%20%7C%20Disponibili-0078D6?logo=windows&logoColor=white)](https://github.com/EratonHuaikm/Man_C-MWG_project/releases)
[![Status: Operational](https://img.shields.io/badge/Status-Operational%20%7C%20IoT%20%26%20Digital%20Twin-brightgreen)](#)
[![YouTube](https://img.shields.io/badge/YouTube-@EratonHuaikm__Man__C--MWG-FF0000?logo=youtube&logoColor=white)](https://www.youtube.com/@eratonhuaikm_man_c-mwg)

👉 **Download diretto degli APK funzionanti e delle build `.exe`:** [Vai alla pagina Releases](https://github.com/EratonHuaikm/Man_C-MWG_project/releases)  
> **EN:** Direct download of working APKs and `.exe` builds: [Go to Releases page](https://github.com/EratonHuaikm/Man_C-MWG_project/releases)

🎥 **Demo Video & Canale Ufficiale YouTube:** [Guarda l'app in azione su @EratonHuaikm_Man_C-MWG](https://www.youtube.com/@eratonhuaikm_man_c-mwg)  
> **EN:** Demo Video & Official YouTube Channel: [Watch the app in action on @EratonHuaikm_Man_C-MWG](https://www.youtube.com/@eratonhuaikm_man_c-mwg)

---

## 🚀 Software Distribuito, Roadmap e Aree di Lavoro / Distributed Software, Roadmap & Work Areas

Il progetto **Man_C-MWG** sviluppa e distribuisce software funzionante multipiattaforma, affiancato da moduli di simulazione, integrazione hardware e test diretti sul campo:

> **EN:** The **Man_C-MWG** project develops and distributes working cross-platform software, alongside simulation modules, hardware integration, and direct field testing:

* **Applicazioni Android (`.apk`) & Software Windows (`.exe`) — Già Disponibili e Funzionanti:** Distribuzione attiva nella sezione [Releases](https://github.com/EratonHuaikm/Man_C-MWG_project/releases) di pacchetti compilati e pronti all'uso (tra cui **`Little-Batway.apk`** per Android e **`SEI_Vault_Suite.exe`** per Windows), indipendenti, zero-cloud e collaudati offline su dispositivi reali:  
  > **EN:** **Android Applications (`.apk`) & Windows Software (`.exe`) — Already Available & Working:** Active distribution in the [Releases](https://github.com/EratonHuaikm/Man_C-MWG_project/releases) section of compiled, ready-to-use packages (including **`Little-Batway.apk`** for Android and **`SEI_Vault_Suite.exe`** for Windows), standalone, zero-cloud, and tested offline on real devices:

| Software / Modulo (EN: Module) | Versione | Architettura & Funzione Principale / Architecture & Main Function | Release |
| :--- | :---: | :--- | :---: |
| **SBRW VACUUM** | `v1.0.0` | Pulitore Android standalone (modalità `Adb` TCP `127.0.0.1:5555` pure-Python RSA e `×Adb` senza root), telemetria RAM/Storage reale, protezione `/ABC/` e auto-exit.<br><sub>**EN:** Standalone Android cleaner (`Adb` TCP `127.0.0.1:5555` pure-Python RSA and rootless `×Adb` modes), real RAM/Storage telemetry, `/ABC/` protection, and auto-exit.</sub> | [Scarica](https://github.com/EratonHuaikm/Man_C-MWG_project/releases/tag/v1.0.0) |
| **STRONG-Browser** | `v1.1.1` | Micro-browser Android effimero (Kivy + Hardened WebView + motore nativo C++17 `libstrong_shield.so`), Threat Intelligence Live (147.1k+ regole), anti-fingerprinting, sanitizzazione URL e `PANIC WIPE` istantaneo.<br><sub>**EN:** Ephemeral Android micro-browser (Kivy + Hardened WebView + C++17 native engine `libstrong_shield.so`), Live Threat Intelligence (147.1k+ rules), anti-fingerprinting, URL sanitization, and instant `PANIC WIPE`.</sub> | [Scarica](https://github.com/EratonHuaikm/Man_C-MWG_project/releases/tag/strong-browser-v1.1.1) |
| **AiLU (AI_LOCAL_UNI)** | `v2.3.0` | *Universal API Sentinel* locale e zero-cloud per Android: diagnostica hardware, telemetria kernel/rete, scansione porta ADB `5555` e salvataggio su JSON.<br><sub>**EN:** Local, zero-cloud *Universal API Sentinel* for Android: hardware diagnostics, kernel/network telemetry, ADB port `5555` scan, and JSON export.</sub> | [Scarica](https://github.com/EratonHuaikm/Man_C-MWG_project/releases/tag/v2.3.0) |
| **BIOLMEDICARE - IKARO SBRW** | `v8.6` | Suite offline per Android con motore OCR locale Google ML Kit, ricostruzione tabellare e inferenza su `SBRW_Medical_DB.json` (vedi cartella `IKARO-SBRW-v8.6`).<br><sub>**EN:** Offline Android suite with local Google ML Kit OCR engine, table reconstruction, and inference on `SBRW_Medical_DB.json` (see `IKARO-SBRW-v8.6` folder).</sub> | [Scarica](https://github.com/EratonHuaikm/Man_C-MWG_project/releases/tag/v8.6-ikaro) |
| **SBRW-GE Titan Core** | `v1.0.0-titan` | Monolite offline con architettura di sviluppo isolata, cifratura AES-256, zero-cloud e protocollo `gvn 4` integrato.<br><sub>**EN:** Offline monolith with isolated development architecture, AES-256 encryption, zero-cloud, and integrated `gvn 4` protocol.</sub> | [Scarica](https://github.com/EratonHuaikm/Man_C-MWG_project/releases/tag/v1.0.0-titan) |

  * *Altre nuove release / Little-Batway/SEI_Vault_Suite.exe, sia per Android (`.apk`) che per Windows (`.exe`), verranno rilasciate progressivamente sotto licenza GNU GPLv3.*  
    > **EN:** *Additional releases / Little-Batway / SEI_Vault_Suite.exe, for both Android (`.apk`) and Windows (`.exe`), will be released progressively under the GNU GPLv3 license.*
* **Eseguibili Windows PC (`.exe`) — In Rilascio Futuro:** Pacchetti desktop standalone per Windows PC con dashboard locali (Tkinter e interfacce HTML/JS) in fase di preparazione per il caricamento futuro nelle *Releases*.  
  > **EN:** **Windows PC Executables (`.exe`) — Upcoming Release:** Standalone Windows PC desktop packages with local dashboards (Tkinter and HTML/JS interfaces) currently being prepared for future *Releases*.
* **Test e Simulazione su Dispositivi Veri:** Verifica continua direttamente su hardware reale (smartphone Android e PC desktop) per validare prestazioni, stabilità, gestione della memoria, interfaccia grafica e operatività offline.  
  > **EN:** **Testing & Simulation on Real Devices:** Continuous verification directly on real hardware (Android smartphones and desktop PCs) to validate performance, stability, memory management, UI, and offline operation.
* **HUCORE Clinical Core con Integrazione IoT e Ponte Hardware I/O:** Architettura modulare dotata di bridge seriale (`SBRW_Hardware_IO`, comunicazione seriale COM/UART a `115200 bps`) per il collegamento diretto a sensori fisici, microcontrollori, dispositivi IoT e attuatori esterni, con passaggio automatico in modalità *Digital Twin (Self)* quando l'hardware non è connesso.  
  > **EN:** **HUCORE Clinical Core with IoT Integration & Hardware I/O Bridge:** Modular architecture featuring a serial bridge (`SBRW_Hardware_IO`, COM/UART serial communication at `115200 bps`) for direct connection to physical sensors, microcontrollers, IoT devices, and external actuators, with automatic fallback to *Digital Twin (Self)* mode when hardware is disconnected.
* **Digital Twin (Gemello Digitale):** Modelli virtuali persistenti ad anello chiuso (*Closed-Loop*) come **HUCORE Clinical Core**, con salvataggio continuo dello stato su JSON, elaborazione tensoriale e telemetria in tempo reale.  
  > **EN:** **Digital Twin:** Persistent closed-loop virtual models such as **HUCORE Clinical Core**, with continuous JSON state persistence, tensor processing, and real-time telemetry.
* **Moduli Core, Interfacce e Specifiche:** Sorgenti Python, dashboard web locali (`SEI_CORE.html`, `interfaccia.html`), documentazione tecnica e script operativi.  
  > **EN:** **Core Modules, Interfaces & Specifications:** Python sources, local web dashboards (`SEI_CORE.html`, `interfaccia.html`), technical documentation, and operational scripts.

---

## 🔐 Certificazione Crittografica (Digital Patent & Integrity Seal) / Cryptographic Certification

* **File Certificato:** `hucore_clinical_core.py`  
  > **EN:** **Certified File:** `hucore_clinical_core.py`
* **Algoritmo di Hashing:** SHA-256  
  > **EN:** **Hash Algorithm:** SHA-256
* **SHA-256 UFFICIALE:** `091d7b502a0525e8c472f2c372224d6dc1ede8909cfb84cca60c8c0ec7f0ba25`  
  > **EN:** **OFFICIAL SHA-256:** `091d7b502a0525e8c472f2c372224d6dc1ede8909cfb84cca60c8c0ec7f0ba25`
* **Uso Non Clinico:** Il modulo HUCORE non è testato clinicamente su esseri umani ed è rilasciato esclusivamente per simulazione virtuale, studio e ricerca scientifica. Non è un dispositivo medico certificato.  
  > **EN:** **Non-Clinical Use:** The HUCORE module is not clinically tested on humans and is released exclusively for virtual simulation, study, and scientific research. It is not a certified medical device.
* **Clausola Free World & Esclusione di Responsabilità:** **AI-KM / SBRW-GE** è un progetto *Free World*. Chiunque può sviluppare o migliorare il sistema nel rispetto della licenza, ma il progetto e il creatore **non sono responsabili** per eventuali malfunzionamenti del sistema o del programma, né per eventuali danni a persone o cose derivanti dal suo utilizzo.  
  > **EN:** **Free World Clause & Disclaimer:** **AI-KM / SBRW-GE** is a *Free World* project. Anyone may develop or improve the system in compliance with the license, but the project and its creator **are not liable** for any system or program malfunctions, nor for any damages to persons or property arising from its use.

---

## 🔬 Obiettivo del Progetto e Ricerca Privata, Indipendente Sviluppo e Hobbistica / Project Goal, Private Research & Independent Development

I nomi (**AI-KM / HuCore / SeiCore / SBRW-GE**) sono moduli che rappresentano l'insieme dell'Ecosistema **AI + Human** (vedi: [MAN_C_MWG](https://github.com/EratonHuaikm/Man_C-MWG_project/blob/main/MAN_C_MWG)).

> **EN:** The names (**AI-KM / HuCore / SeiCore / SBRW-GE**) are modules representing the overall **AI + Human** Ecosystem (see: [MAN_C_MWG](https://github.com/EratonHuaikm/Man_C-MWG_project/blob/main/MAN_C_MWG)).

---

L'algoritmo **HUCORE Clinical Core** unisce in un unico ciclo di controllo cibernetico:

> **EN:** The **HUCORE Clinical Core** algorithm combines into a single cybernetic control loop:

1. **Telemetria, IoT e Gemello Digitale Persistente:** Acquisizione di flussi dati (da bridge seriale hardware/IoT o simulatore interno) e monitoraggio dei parametri neurologici e motori chiave (**MRC**, **Berg Balance Scale**, **VDC**).  
   > **EN:** **Telemetry, IoT & Persistent Digital Twin:** Acquisition of data streams (from hardware/IoT serial bridge or internal simulator) and monitoring of key neurological and motor parameters (**MRC**, **Berg Balance Scale**, **VDC**).
2. **Elaborazione Tensoriale:** Modelli basati su TensorFlow per la stima del carico articolare, della fatica neuromuscolare e del recupero stimato.  
   > **EN:** **Tensor Processing:** TensorFlow-based models for estimating joint load, neuromuscular fatigue, and estimated recovery.
3. **Logica di Sicurezza e Prevenzione:** Rilevamento preventivo del rischio di lesione, modulazione del carico e attivazione di protocolli di emergenza e mantenimento omeostatico.  
   > **EN:** **Safety & Prevention Logic:** Early injury-risk detection, load modulation, and activation of emergency and homeostatic maintenance protocols.

La struttura è privata e non finanziata da nessun ente o privato; in tale circostanza tutte le creazioni, incluse simulazioni o prodotti finiti, sono a titolo gratuito. I prodotti e le simulazioni sono pensati come appoggio allo studio per studenti, ricercatori e start-up biomediche (o non), offrendo una base open-source robusta per studiare i sistemi ad anello chiuso (*Closed-Loop*), i Digital Twin e l'integrazione IoT in ambito riabilitativo e tecnologico.

> **EN:** The organization is private and not funded by any public or private entity; under these circumstances, all creations, including simulations or finished products, are provided free of charge. Products and simulations are designed as study aids for students, researchers, and biomedical (or non-biomedical) startups, offering a solid open-source foundation to study closed-loop systems, Digital Twins, and IoT integration in rehabilitation and technology.

Per contatti diretti: **Posta Git**.  
> **EN:** For direct contact: **Git Mail**.

---

## 📜 Licenza d'Uso (GNU GPLv3) / License

I codici e i software sono distribuiti nel bene comune, sotto i termini della **GNU General Public License v3.0 (GPLv3)**. È possibile redistribuire e/o modificare i codici sorgente sotto i termini della licenza GPLv3 così come pubblicata dalla Free Software Foundation.

> **EN:** Code and software are distributed for the common good under the terms of the **GNU General Public License v3.0 (GPLv3)**. You may redistribute and/or modify the source code under the terms of the GPLv3 license as published by the Free Software Foundation.

```text
HUCORE Clinical Core (Simulation Edition)
Copyright (C) 2026 SBRW-GE / Make World Green 🌍
Official SHA-256: 091d7b502a0525e8c472f2c372224d6dc1ede8909cfb84cca60c8c0ec7f0ba25

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU General Public License for more details.
