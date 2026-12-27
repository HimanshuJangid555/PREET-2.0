# HJ · PREET 2.0 — PREETX Desktop + SONAM Android Ecosystem

**Created by [Himanshu Sharma (HJ)](https://github.com/HimanshuJangid555)** · Offline-First AI · Dual-Node Routing (`PREET ↔ SONAM`) · Privacy-Locked Multi-Device Companion

![Platforms](https://img.shields.io/badge/Platforms-macOS%20%7C%20Windows%20%7C%20Linux%20%7C%20Android%20(SONAM)-38bdf8?style=for-the-badge)
![Privacy](https://img.shields.io/badge/100%25%20Offline%20Core-HMAC--SHA256%20LAN-4ade80?style=for-the-badge)
![Release](https://img.shields.io/badge/Version-2.0%20(PREETX%20%2B%20SONAM)-a78bfa?style=for-the-badge)

![PREET 2.0 Showcase](assets/images/preet_2_hero.png)

**HJ · PREET 2.0** upgrades the offline-first personal assistant into a synchronized dual-node ecosystem combining **PREET Desktop** (`macOS Apple Silicon & Intel`, `Windows 10/11`, `Linux X11/Wayland`) with **SONAM Android** — running **100% locally** with zero cloud accounts, zero paid API keys, and zero personal telemetry.

---

## How to Use This Repository

This repository (`PREET-2.0`) distributes ready-to-run installers for every supported device alongside visual architecture & troubleshooting guides:

| Folder / File | What It Contains |
| :--- | :--- |
| [`PREET-2.0/`](PREET-2.0/) | **All-in-One Package Folder** containing `macOS/`, `Windows/`, `Linux/`, `Android/`, `iOS-iPadOS/`, and `PREET-Guide/` together in one place. |
| [`PREET-2.0/macOS/`](PREET-2.0/macOS/) | Dedicated `.dmg` & `.pkg` installers for **Apple Silicon** (`arm64`) and **Intel** (`x86_64`) Macs. |
| [`PREET-2.0/Windows/`](PREET-2.0/Windows/) | Self-contained **Windows 10/11** setup `.zip`, `.cmd` launchers, and optional `.NET 8` native agent scripts. |
| [`PREET-2.0/Linux/`](PREET-2.0/Linux/) | Portable **Linux** `.tar.gz` bundle + `systemd` user service template (`preet-agent.service`). |
| [`PREET-2.0/Android/`](PREET-2.0/Android/) | Native **SONAM** Android companion installer (`HJ-SONAM-Android-2.0.0.apk`, Android 8.0+). |
| [`PREET-2.0/PREET-Guide/`](PREET-2.0/PREET-Guide/README.md) | Complete product overview, routing lifecycle, voice commands, and OS troubleshooting guide. |
| [`assets/images/`](assets/images/) | Visual architecture, UI HUD, and routing diagrams used in documentation. |

> **Browse Direct Downloads:** Visit the [**PREET 2.0 Releases Page**](https://github.com/HimanshuJangid555/PREET-2.0/releases) to download installers directly.

---

## Direct Downloads & Platform Installation Guide

| Platform / Device | Installer Package | Repository Path |
| :--- | :--- | :--- |
| **macOS — Apple Silicon (`M1 / M2 / M3 / M4`)** | [**`HJ-PREET-2.0.0-macOS-AppleSilicon.dmg`**](https://github.com/HimanshuJangid555/PREET-2.0/releases/download/v2.0.0/HJ-PREET-2.0.0-macOS-AppleSilicon.dmg) · [`.pkg`](https://github.com/HimanshuJangid555/PREET-2.0/releases/download/v2.0.0/HJ-PREET-2.0.0-macOS-AppleSilicon.pkg) | [`PREET-2.0/macOS/Apple-Silicon/`](PREET-2.0/macOS/Apple-Silicon/) |
| **macOS — Intel (`x86_64`)** | [**`HJ-PREET-2.0.0-macOS-Intel.dmg`**](https://github.com/HimanshuJangid555/PREET-2.0/releases/download/v2.0.0/HJ-PREET-2.0.0-macOS-Intel.dmg) · [`.pkg`](https://github.com/HimanshuJangid555/PREET-2.0/releases/download/v2.0.0/HJ-PREET-2.0.0-macOS-Intel.pkg) | [`PREET-2.0/macOS/Intel/`](PREET-2.0/macOS/Intel/) |
| **Windows 10 / 11 (`64-bit`)** | [**`HJ-PREET-2.0.0-Windows-Setup.zip`**](https://github.com/HimanshuJangid555/PREET-2.0/releases/download/v2.0.0/HJ-PREET-2.0.0-Windows-Setup.zip) | [`PREET-2.0/Windows/`](PREET-2.0/Windows/) |
| **Linux (`x86_64 / arm64`)** | [**`HJ-PREET-2.0.0-Linux.tar.gz`**](https://github.com/HimanshuJangid555/PREET-2.0/releases/download/v2.0.0/HJ-PREET-2.0.0-Linux.tar.gz) | [`PREET-2.0/Linux/`](PREET-2.0/Linux/) |
| **Android Phone (`SONAM 2.0`, Android 8.0+)** | [**`HJ-SONAM-Android-2.0.0.apk`**](https://github.com/HimanshuJangid555/PREET-2.0/releases/download/v2.0.0/HJ-SONAM-Android-2.0.0.apk) | [`PREET-2.0/Android/`](PREET-2.0/Android/) |

### 1. macOS (Apple Silicon & Intel)
1. Download the matching `.dmg` for your Mac (`AppleSilicon` or `Intel`).
2. Open the `.dmg` and double-click **`Install-HJ-PREET.command`** (clears macOS Gatekeeper quarantine, installs `HJ-PREET.app` to `/Applications`, registers Login Auto-Start, and launches PREET).
3. Grant **Microphone**, **Speech Recognition**, and **Accessibility** (**System Settings → Privacy & Security → Accessibility → HJ-PREET**) when prompted.

### 2. Windows 10 / 11 (Zero Extra SDK Required)
1. Download and extract **`HJ-PREET-2.0.0-Windows-Setup.zip`** *(requires Python 3.10+ on `PATH`)*.
2. Double-click **`Setup-HJ-PREET.cmd`** — it configures auto-start, builds native `.NET 8` helpers if installed (otherwise uses the built-in Python/Win32 bridge with 0–100% volume, WMI brightness, battery/HFP status, and `LockWorkStation`), creates a **`HJ PREET`** Desktop shortcut, and launches PREET.

### 3. Linux (Ubuntu / Debian / Arch / Fedora)
```bash
tar -xzf HJ-PREET-2.0.0-Linux.tar.gz && cd HJ-PREET-2.0.0-Linux
./install_preet_linux.sh
```
- Creates an app launcher (`hj-preet.desktop`) and starts the local web console at `http://127.0.0.1:8765/`.
- Optional tools for full X11/Wayland desktop control: `xdotool`, `playerctl`, `pactl`/`wpctl`, `brightnessctl`, `nmcli`.

### 4. Android (`SONAM 2.0` Companion APK)
1. Download and install **`HJ-SONAM-Android-2.0.0.apk`** (enable **"Install unknown apps"** if prompted).
2. Grant **Microphone**, **Phone / Answer Phone Calls**, **Notification Access** (required for live Call & Message mirroring), **Bluetooth Connect**, and **Accessibility** inside **SONAM ⚙ Settings**.
3. **Pair with PREET Desktop (Bluetooth + Wi-Fi Range):**
   - On **PREET Desktop**, open **Settings → Paired Nodes (SONAM)** and click **`📶 Scan Bluetooth`** (to bind your phone) and **`🔄 Fresh Random Code`** (generates a unique single-use 6-digit code + LAN Core URL every time).
   - On **SONAM Android → ⚙ Settings**, tap **`🔍 Auto-Discover PREET on Wi-Fi / Hotspot`**, enter the fresh 6-digit code, and tap **`🔗 Verify Random Code & Pair Device`**.
   - Optional: Enable **`🔒 Auto-Lock Desktop When SONAM Disconnects / Out of Range`** in PREET Settings so your Mac/PC locks automatically when SONAM disconnects or leaves Bluetooth/Wi-Fi range.

---

## Architecture & Strict Target Routing (`PREET ↔ SONAM`)

![PREET 2.0 Architecture and Routing](assets/images/preet_2_architecture.png)

### How Commands Route Safely
- **Default = Local Node (`self`):** Commands run on the device you spoke to unless you explicitly target the peer device or switch the bottom **Target Selector Pill** (`Target: Auto → PREET → SONAM`).
- **Explicit Cross-Device Commands:**
  - From **PREET Desktop** → `"lock sonam"`, `"brightness 50 in sonam"`, `"ring sonam"`, `"send this reading to sonam"`
  - From **SONAM Android** → `"Sonam, lock preet"`, `"Sonam, volume up on preet"`, `"Sonam, brightness 70 on mac"`
- **Multi-Step Chained Commands:** Say `"pause music, volume 20 and lock sonam"` — PREET splits each action cleanly and routes each step to its exact target node.
- **Honest Offline Guard:** Every command checks live heartbeat freshness (`<= 12s`). If SONAM or PREET is offline, it **never fakes success** — it immediately says `"Sir, Sonam is not connected."` or `"Sir, Preet is not connected."`.

---

## Interactive HUD, Call Banner & Feature Toggles

![PREET 2.0 Live UI and Companion HUD](assets/images/preet_2_ui_features.png)

- **Top-Left Link Chip (`SONAM • Online / Offline`):** Live connection & battery indicator inside the Owner Pill — click to open **Paired Nodes (SONAM)** for Fresh Random Pairing Code, Bluetooth device scan, **Auto-Lock on Disconnect**, **Test Call / Test Msg HUD**, **Ring Device**, or **Revoke**.
- **Corner `"Connected"` / `"Disconnected"` HUD Toast:** Displays a non-blocking 3-second glassmorphic pill (`● Connected • SONAM • 88%` / `○ Disconnected • SONAM`) when link state changes.
- **Incoming Call & Message Banners + Auto-Pause Media:** When SONAM receives a Phone, SMS, WhatsApp, Instagram, or Telegram call or message, PREET pauses desktop media automatically and opens a live HUD card (**`📞 Accept (PC Mic)`**, **`✕ Decline`**, **`🔊 Read Aloud`**, **`✓ Dismiss`**) on both the main PREET app and Desktop Companion.
- **5th Companion Widget (`SONAM Companion Link`):** Displays Node, Status, Battery %, Free Storage, and masked Network IP (`Hidden (Protected)`) cleanly stacked below the 4 desktop telemetry cards.
- **Cybernetic Eye HUD Toggle & Quantum Shockwave:** Floating circular Cyber-Eye lens on the Desktop & UI toggles Desktop Apps/Pure View (`Show/Hide Items`) with hexagonal quantum lattice shockwaves, 3D orbital gyro rings, orbiting telemetry nodes, and tactical corner reticles (preserving the exact HJ character portrait).
- **100% Offline AI Agents Suite (Zero Cloud APIs):**
  - **Offline Dictionary (`dictionary.json`):** Say `"define algorithm"` or `"meaning of quantum"` completely offline.
  - **Workspace Matrix Presets:** `"coding mode"`, `"study mode"`, `"gaming mode"`, `"cyber audit mode"`, `"chill mode"`, `"creator mode"` — orchestrates local apps, audio, and display settings.
  - **Macro Protocols:** `"protocol lockdown"`, `"protocol focus"`, `"protocol cinema"`, `"protocol night"`.
  - **Cerebro Semantic Memory Graph & Timers:** `"link PREET Core to SQLite Brain"`, `"recall SQLite Brain"`, `"set timer for 2 minutes"`, `"scan lan"`, `"organize downloads"` / `"undo organize"`, `"clear clipboard"`.
- **Background Continuity:** Closing the main console window keeps PREET Core, Voice/Alerts, Timers, Desktop Companion, and SONAM Link running seamlessly in the background.
- **Modular Feature Toggles (DB v6 + Persistent Vault):**
  - `Proximity Auto-Lock` (**Default OFF** — one device never auto-locks another unless you turn it on)
  - `Corner "Connected" HUD Toast` (Default **ON**)
  - `Bluetooth HFP Call Routing` (Default **ON**)
  - `Auto-Pause Media on Call` (Default **ON**)
  - `Shared Clipboard Sync` (Default **ON**)
  - `Wi-Fi Direct / LAN File Browser` (Default **ON**)
  - `Low-RAM Lite Mode (<= 4.5 GB)` (**Auto**)

---

## Security & Privacy Guarantees

- **LAN-Ready Core + Strict Offline Guard:** PREET Core binds cleanly so paired peers on your local Wi-Fi/Hotspot can talk over LAN, while blocking any unauthenticated remote request.
- **HMAC-SHA256 Authenticated Remote Execution:** Cross-device `/api/v1/remote/execute` requests are signed and verified using a locally generated shared secret.
- **No Arbitrary Shell Execution:** All natural-language inputs pass through strict schema allowlists (`shared/schemas/capabilities.json`) and risk policies before execution.
- **Lock-Screen Privacy:** Desktop overlays and continuous mic listening pause immediately when the screen locks.

---

**Developed by [Himanshu Sharma (HJ)](https://github.com/HimanshuJangid555)** · See [`PREET-2.0/PREET-Guide/`](PREET-2.0/PREET-Guide/README.md) for the complete user & troubleshooting handbook.
