

# SEI Vault Suite (WindowsSEI) Applicazione desktop Windows in **Python + Tkinter** (compilata con PyInstaller su Python 3.12) in un **singolo eseguibile unificato** (`SEI_Vault_Suite.exe`): integra il bridge USB-to-TCP **AdbAI**, il modulo **Comet v3.1 Vault** (trasmissione cifrata streaming **AES-256-GCM + PBKDF2-HMAC-SHA256**, formato `CMT3`, estrazione `PULL`, decifratura locale e doppia verifica **SHA-256**) e un motore ADB unico e thread-safe (`EMBEDDED ADB`). > **Regola operativa:** evita operazioni ADB concorrenti durante le trasmissioni e verifica sempre l'integrità tramite `SHA256SUMS.txt` prima dell'uso. ## Funzionalità principali * **Motore ADB unificato:** gestione thread-safe senza doppi `.exe` annidati o conflitti su `_MEIPASS`. * **Bridge USB-to-TCP (5555):** guida rapida integrata (`First Guide`) per preparare il dispositivo Android e avviare il collegamento. * **Vault cifrato CMT3:** cifratura/decifratura streaming AES-256-GCM + PBKDF2-HMAC-SHA256, anti-TOCTOU, sanitizzazione nomi Windows, gestione collisioni e doppia SHA-256 con rollback remoto. * **Zero cloud:** flusso locale via USB/ADB senza dipendenze cloud esterne. ## Gallerie schermate (A–F) | A | B | C | D | E | F | |---|---|---|---|---|---| | ![A](A.png) | ![B](B.png) | ![C](C.png) | ![D](D.png) | ![E](E.png) | ![F](F.png) | * **A:** stato `NESSUN TELEFONO` su AdbAI e log `Nessun dispositivo ADB connesso`. * **B:** suite operativa con moduli `[00]`–`[03]` e motore `EMBEDDED ADB`. * **C:** payload caricato in rampa (`sha.py`) e chiave inserita nel modulo `[00]`. * **D:** avviso `Chiave Richiesta` (minimo 6 caratteri) prima del lancio cifrato. * **E:** conferma `Lancio Cifrato Completato` con SHA-256 cifrato, SHA-256 origine e controllo USB. * **F:** stato/avviso aggiuntivo di decifratura o sessione (`DECRIPTA`). ## Struttura consigliata nel repository ```text WindowsSEI/ ├── README.md ├── sei_vault_suite.py ├── build_sei_vault_suite.bat ├── A.png ├── B.png ├── C.png ├── D.png ├── E.png └── F.png 

Preparazione Android (USB)

Apri Impostazioni -> Informazioni del Telefono.

Tocca 7 volte su Numero Build fino a "Adesso sei uno sviluppatore".

Cerca e apri Opzioni Sviluppo, verifica che siano attive e abilita Debug USB.

Collega il cavo USB, accetta la richiesta RSA sul telefono e premi Connect Adb/PC_usb.

Procedura d'uso

Avvia SEI_Vault_Suite.exe e verifica che il motore ADB risulti pronto.

Usa la sezione bridge/connessione per agganciare il dispositivo via USB/TCP.

Imposta la chiave segreta (almeno 6 caratteri) nel modulo [00].

Usa [01] per trasmissione cifrata, [02] per estrazione (PULL) e [03] (DECRIPTA) per la decifratura locale.

Sblocco residui da CMD (se un processo resta appeso)

tasklist /fi "imagename eq SEI_Vault_Suite.exe" tasklist /fi "imagename eq adb.exe" taskkill /f /im SEI_Vault_Suite.exe /t 2>nul taskkill /f /im adb.exe /t 2>nul 

Diagnostica rapida

Avvio bloccato o crash: ricompila una copia temporanea con --console su Python 3.12 per leggere il traceback e controlla la quarantena antivirus su adb.exe / DLL estratte in %TEMP%.

PyInstaller non trovato: usa il percorso esplicito dell'interprete Python 3.12 installato (python.exe -m PyInstaller).

Avviso legale e licenza

Il software è fornito "AS IS", senza alcuna garanzia esplicita o implicita. Il creatore non si assume alcuna responsabilità per l'uso improprio o per danni derivanti dall'impiego del programma; ogni responsabilità ricade sull'utente finale. Rilascio Open Source con licenza GPLv3 GVN.

Make World Green 🌍
