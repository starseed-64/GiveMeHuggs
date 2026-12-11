<p align="center">
  <img src="assets/givemehuggs_logo.png" alt="GiveMeHuggs Logo" width="180" />
</p>

<p align="center">
  <strong>Download Huggingface models, datasets, and spaces locally<br /> in seconds with optional WAV audio extraction.</strong>
</p>

<p align="center">
  <img src="assets/screenshot.png" alt="GiveMeHuggs Web UI Screenshot" width="680" />
</p>

## Features

- **Supports Models, Datasets, and Spaces**: Paste any `https://huggingface.co/...` URL or `owner/repo` shorthand.
- **Native Folder Picker**: Browse and select your destination directory using your OS's native folder dialog.
- **Audio Dataset Unpacking**: Optionally extract Hugging Face Parquet audio datasets into `.wav` files + `transcripts.csv` (`filename`, `split`, `transcript`, `speaker_id`).
- **Private & Gated Repos**: Optional Hugging Face access token (`hf_...`) support.
- **Cross-Platform**: Runs on **macOS** and **Windows** (plus Linux) with zero external web framework dependencies.

---

## Installation

### Prerequisites
- Python **3.10+** (with `tkinter`, included in standard Python installers on macOS and Windows)

### 1. Clone the repository
```bash
git clone https://github.com/starseed-64/GiveMeHuggs.git
cd GiveMeHuggs
```

### 2. Create a virtual environment and install dependencies

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (Command Prompt / PowerShell):**
```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

> **Optional (Audio Dataset Extraction):**  
> If you want to unpack audio datasets into `.wav` files and `transcripts.csv`, also install:
> ```bash
> pip install datasets soundfile
> ```

---

## Usage

### macOS
- **App Bundle:** Double-click `GiveMeHuggs.app` (if you cloned the repo into a different path than `/Users/Q507731/Documents/PROJECTS/GiveMeHuggs`, open `GiveMeHuggs.app` in Automator and update the `.venv/bin/python` and `hf_downloader.pyw` paths).
- **Command Line:**
  ```bash
  .venv/bin/python hf_downloader.pyw
  ```

### Windows
- **One-Click Launcher:** Double-click `GiveMeHuggs.bat` (uses `.venv\Scripts\pythonw.exe` if present, or system `pythonw`/`pyw` with no console window).
- **Direct Launch:** Double-click `hf_downloader.pyw`, or run from a terminal:
  ```bat
  .venv\Scripts\pythonw.exe hf_downloader.pyw
  ```

### Downloading a Repository
1. Launch GiveMeHuggs — your default browser will open automatically to the local Web UI.
2. Paste a Hugging Face URL (e.g. `https://huggingface.co/datasets/owner/dataset-name` or `owner/model-name`).
3. Choose your destination folder (defaults to `~/Downloads/HuggingFace`).
4. Optionally check **Create repo subfolder** and/or **Unpack audio dataset to .wav + transcripts.csv**.
5. Enter your Hugging Face access token if the repository is private or gated.
6. Click **Download All Files** and monitor progress in the live log console.
7. Click **Quit App** in the top-right when you are done to stop the background server.

---

## Contributors

- **starseed-64** — Creator & Maintainer
- **Antigravity** — AI Coding Assistant (Windows compatibility, macOS app fixes, UI integration, and documentation)
