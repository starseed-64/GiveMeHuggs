import csv
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urlparse
import webbrowser

# When launched via pythonw.exe on Windows, stdout/stderr are None, which
# causes libraries like tqdm / huggingface_hub to fail on .write().
if sys.stdout is None:
  sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
  sys.stderr = open(os.devnull, "w", encoding="utf-8")

from huggingface_hub import snapshot_download

# --- Application State ---
STATE = {
    "status": "idle",  # idle | running | done | error
    "logs": [],
    "target_dir": "",
    "error": "",
}
STATE_LOCK = threading.Lock()
SERVER_REF = None


def log_msg(msg: str):
  timestamp = time.strftime("%H:%M:%S")
  with STATE_LOCK:
    STATE["logs"].append(f"[{timestamp}] {msg}")


def parse_hf_url(url: str):
  url = url.strip()
  if not url:
    raise ValueError("Please enter a Hugging Face URL.")

  if not url.startswith(("http://", "https://")):
    parts = [p for p in url.strip("/").split("/") if p]
    if len(parts) >= 2:
      return "model", f"{parts[0]}/{parts[1]}"
    raise ValueError(
        "Invalid repository format. Use a full URL or 'owner/repo'."
    )

  parsed = urlparse(url)
  if "huggingface.co" not in parsed.netloc:
    raise ValueError("URL must be from huggingface.co")

  parts = [p for p in parsed.path.strip("/").split("/") if p]
  if not parts:
    raise ValueError("Could not find repository name in URL.")

  if parts[0] in ("datasets", "spaces"):
    repo_type = parts[0].rstrip("s")
    if len(parts) < 3:
      raise ValueError(f"Incomplete {repo_type} URL.")
    repo_id = f"{parts[1]}/{parts[2]}"
  else:
    repo_type = "model"
    if len(parts) < 2:
      raise ValueError("Incomplete model URL.")
    repo_id = f"{parts[0]}/{parts[1]}"

  return repo_type, repo_id


def pick_folder_dialog(initial_dir: str) -> str:
  script = (
      "import os, sys, tkinter as tk; "
      "from tkinter import filedialog; "
      "root = tk.Tk(); "
      "root.withdraw(); "
      "root.attributes('-topmost', True); "
      "d = sys.argv[1] if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]) else None; "
      "print(filedialog.askdirectory(initialdir=d) or ''); "
      "root.destroy()"
  )
  kwargs = {"capture_output": True, "text": True}
  if sys.platform == "win32":
    kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
  try:
    res = subprocess.run([sys.executable, "-c", script, initial_dir], **kwargs)
    if res.returncode == 0:
      return res.stdout.strip()
  except OSError:
    pass
  return ""


def open_folder_in_os(path: str):
  if not os.path.isdir(path):
    return
  if sys.platform == "win32":
    os.startfile(os.path.normpath(path))
  elif sys.platform == "darwin":
    subprocess.Popen(["open", path])
  else:
    subprocess.Popen(["xdg-open", path])


def unpack_audio_dataset(repo_id: str, target_dir: str, token: str | None):
  try:
    from datasets import load_dataset
    import soundfile as sf
  except ImportError:
    log_msg(
        "Skipped WAV extraction: run 'pip install datasets soundfile' to enable"
        " it."
    )
    return

  log_msg("Unpacking Parquet audio rows into .wav files...")
  ds = load_dataset(repo_id, token=token)
  wav_dir = os.path.join(target_dir, "extracted_wavs")
  os.makedirs(wav_dir, exist_ok=True)
  csv_path = os.path.join(wav_dir, "transcripts.csv")

  count = 0
  with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["filename", "split", "transcript", "speaker_id"])

    for split_name, split_ds in ds.items():
      if "audio" not in split_ds.column_names:
        log_msg(
            f"Split '{split_name}' has no 'audio' column; skipping WAV export."
        )
        continue
      for i, row in enumerate(split_ds):
        audio = row["audio"]
        fname = f"{split_name}_{i:04d}.wav"
        sf.write(
            os.path.join(wav_dir, fname),
            audio["array"],
            audio["sampling_rate"],
        )
        transcript = row.get("transcript") or row.get("text") or ""
        speaker = row.get("speaker_id") or ""
        writer.writerow([fname, split_name, transcript, speaker])
        count += 1

  log_msg(f"Extracted {count} WAV files + transcripts.csv into {wav_dir}")


def download_worker(
    url: str,
    base_dir: str,
    use_subfolder: bool,
    extract_audio: bool,
    token: str | None,
):
  try:
    repo_type, repo_id = parse_hf_url(url)
    target_dir = (
        os.path.join(base_dir, repo_id.replace("/", "__"))
        if use_subfolder
        else base_dir
    )

    with STATE_LOCK:
      STATE["target_dir"] = target_dir

    os.makedirs(target_dir, exist_ok=True)
    log_msg(f"Detected [{repo_type}] -> {repo_id}")
    log_msg(f"Target folder: {target_dir}")
    log_msg("Downloading repository files from Hugging Face...")

    snapshot_download(
        repo_id=repo_id,
        repo_type=repo_type,
        local_dir=target_dir,
        token=token or None,
    )
    log_msg("Raw repository files downloaded successfully.")

    if extract_audio and repo_type == "dataset":
      unpack_audio_dataset(repo_id, target_dir, token or None)

    log_msg("Complete! All files are ready.")
    with STATE_LOCK:
      STATE["status"] = "done"

  except Exception as exc:
    log_msg(f"ERROR: {exc}")
    with STATE_LOCK:
      STATE["status"] = "error"
      STATE["error"] = str(exc)


# --- Embedded Modern Web UI ---
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>GiveMeHuggs</title>
<link rel="icon" type="image/png" href="/assets/givemehuggs_logo.png" />
<style>
  :root {
    --bg: #0f1117;
    --surface: #181b23;
    --surface-hover: #20242f;
    --border: #2a2f3d;
    --text: #f1f5f9;
    --muted: #94a3b8;
    --accent: #ff9d00;
    --accent-hover: #ffb338;
    --success: #22c55e;
    --error: #ef4444;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    display: flex;
    justify-content: center;
    align-items: center;
    min-height: 100vh;
    padding: 24px;
  }
  .card {
    width: 100%;
    max-width: 680px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 28px;
    box-shadow: 0 20px 50px rgba(0,0,0,0.45);
  }
  .header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 22px;
  }
  .title-group { display: flex; align-items: center; gap: 10px; }
  .brand-logo { height: 38px; width: auto; display: block; }
  .field { margin-bottom: 16px; }
  label {
    display: block;
    font-size: 13px;
    font-weight: 600;
    color: var(--muted);
    margin-bottom: 6px;
  }
  .row { display: flex; gap: 8px; }
  input[type="text"], input[type="password"] {
    width: 100%;
    background: var(--bg);
    border: 1px solid var(--border);
    color: var(--text);
    padding: 11px 14px;
    border-radius: 10px;
    font-size: 14px;
    outline: none;
    transition: border-color 0.15s;
  }
  input:focus { border-color: var(--accent); }
  button {
    cursor: pointer;
    font-family: inherit;
    font-weight: 600;
    font-size: 14px;
    border-radius: 10px;
    border: 1px solid var(--border);
    padding: 11px 16px;
    transition: all 0.15s;
  }
  .btn-secondary {
    background: var(--surface-hover);
    color: var(--text);
    white-space: nowrap;
  }
  .btn-secondary:hover { border-color: var(--muted); }
  .btn-primary {
    width: 100%;
    background: var(--accent);
    color: #111;
    border: none;
    font-weight: 700;
    padding: 13px;
    font-size: 15px;
    margin-top: 6px;
  }
  .btn-primary:hover { background: var(--accent-hover); }
  .btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
  .btn-ghost {
    background: transparent;
    color: var(--muted);
    padding: 6px 10px;
    font-size: 12px;
  }
  .btn-ghost:hover { color: var(--error); border-color: var(--error); }
  .checks {
    display: flex;
    flex-wrap: wrap;
    gap: 18px;
    margin-bottom: 16px;
  }
  .check-item {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: var(--text);
    cursor: pointer;
  }
  .check-item input { accent-color: var(--accent); width: 16px; height: 16px; }
  .progress-wrap {
    height: 4px;
    background: var(--bg);
    border-radius: 99px;
    overflow: hidden;
    margin: 18px 0 12px;
    display: none;
  }
  .progress-wrap.active { display: block; }
  .progress-bar {
    height: 100%;
    width: 40%;
    background: var(--accent);
    border-radius: 99px;
    animation: slide 1.1s infinite ease-in-out;
  }
  @keyframes slide {
    0% { transform: translateX(-100%); }
    100% { transform: translateX(300%); }
  }
  .console {
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    height: 190px;
    overflow-y: auto;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12.5px;
    line-height: 1.55;
    color: #cbd5e1;
    white-space: pre-wrap;
  }
  .actions-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 12px;
  }
  .status-pill { font-size: 12.5px; font-weight: 600; color: var(--muted); }
  .status-pill.done { color: var(--success); }
  .status-pill.error { color: var(--error); }
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <div class="title-group">
        <img src="/assets/givemehuggs.png" alt="GiveMeHuggs" class="brand-logo" />
      </div>
      <button class="btn-ghost" onclick="shutdownServer()" title="Stop background Python server">Quit App</button>
    </div>

    <div class="field">
      <label>Hugging Face Repository URL (Dataset, Model, or Space)</label>
      <input type="text" id="url" placeholder="https://huggingface.co/datasets/meoconxinhxan/trump-speech-dataset-tts" autofocus />
    </div>

    <div class="field">
      <label>Destination Folder</label>
      <div class="row">
        <input type="text" id="folder" value="__DEFAULT_DIR__" />
        <button class="btn-secondary" onclick="browseFolder()">Browse...</button>
      </div>
    </div>

    <div class="checks">
      <label class="check-item">
        <input type="checkbox" id="subfolder" checked />
        Create repo subfolder
      </label>
      <label class="check-item">
        <input type="checkbox" id="extractAudio" />
        Unpack audio dataset to .wav + transcripts.csv
      </label>
    </div>

    <div class="field">
      <label>Hugging Face Access Token (Optional — for private or gated repos)</label>
      <input type="password" id="token" placeholder="hf_..." />
    </div>

    <button class="btn-primary" id="startBtn" onclick="startDownload()">Download All Files</button>

    <div class="progress-wrap" id="progressWrap"><div class="progress-bar"></div></div>

    <div class="console" id="console">Ready. Paste a Hugging Face link above and click Download.</div>

    <div class="actions-bar">
      <span class="status-pill" id="statusText">Idle</span>
      <button class="btn-secondary" id="openFolderBtn" style="display:none; padding: 7px 12px; font-size: 12.5px;" onclick="openFolder()">Open Downloaded Folder</button>
    </div>
  </div>

<script>
  let pollTimer = null;

  async function browseFolder() {
    const current = document.getElementById("folder").value;
    const res = await fetch("/api/browse", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ initial_dir: current })
    });
    const data = await res.json();
    if (data.folder) document.getElementById("folder").value = data.folder;
  }

  async function startDownload() {
    const payload = {
      url: document.getElementById("url").value,
      folder: document.getElementById("folder").value,
      subfolder: document.getElementById("subfolder").checked,
      extract_audio: document.getElementById("extractAudio").checked,
      token: document.getElementById("token").value
    };

    document.getElementById("startBtn").disabled = true;
    document.getElementById("openFolderBtn").style.display = "none";
    document.getElementById("progressWrap").classList.add("active");
    setStatus("Downloading...", "");

    const res = await fetch("/api/download", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) {
      document.getElementById("startBtn").disabled = false;
      document.getElementById("progressWrap").classList.remove("active");
      setStatus(data.error || "Invalid input", "error");
      return;
    }

    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(pollStatus, 600);
  }

  async function pollStatus() {
    const res = await fetch("/api/status");
    const data = await res.json();
    const box = document.getElementById("console");
    if (data.logs.length) {
      box.textContent = data.logs.join("\\n");
      box.scrollTop = box.scrollHeight;
    }

    if (data.status === "done") {
      clearInterval(pollTimer);
      document.getElementById("startBtn").disabled = false;
      document.getElementById("progressWrap").classList.remove("active");
      document.getElementById("openFolderBtn").style.display = "inline-block";
      setStatus("Download complete", "done");
    } else if (data.status === "error") {
      clearInterval(pollTimer);
      document.getElementById("startBtn").disabled = false;
      document.getElementById("progressWrap").classList.remove("active");
      setStatus("Failed", "error");
    }
  }

  async function openFolder() {
    await fetch("/api/open-folder", { method: "POST" });
  }

  async function shutdownServer() {
    await fetch("/api/shutdown", { method: "POST" });
    document.body.innerHTML = "<div style='color:#94a3b8;font-family:sans-serif;'>Server stopped. You can close this tab.</div>";
  }

  function setStatus(text, cls) {
    const el = document.getElementById("statusText");
    el.textContent = text;
    el.className = "status-pill " + cls;
  }
</script>
</body>
</html>
"""


class RequestHandler(BaseHTTPRequestHandler):

  def log_message(self, format, *args):
    pass  # Silence console logging

  def _send_json(self, code: int, payload: dict):
    body = json.dumps(payload).encode("utf-8")
    self.send_response(code)
    self.send_header("Content-Type", "application/json")
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    self.wfile.write(body)

  def do_GET(self):
    if self.path == "/":
      default_dir = os.path.join(
          os.path.expanduser("~"), "Downloads", "HuggingFace"
      )
      page_bytes = HTML_PAGE.replace(
          "__DEFAULT_DIR__", html.escape(default_dir, quote=True)
      ).encode("utf-8")
      self.send_response(200)
      self.send_header("Content-Type", "text/html; charset=utf-8")
      self.send_header("Content-Length", str(len(page_bytes)))
      self.end_headers()
      self.wfile.write(page_bytes)
    elif self.path in ("/assets/givemehuggs.png", "/assets/givemehuggs_logo.png"):
      asset_name = os.path.basename(self.path)
      asset_path = os.path.join(
          os.path.dirname(os.path.abspath(__file__)), "assets", asset_name
      )
      if not os.path.isfile(asset_path):
        self.send_error(404)
        return
      with open(asset_path, "rb") as f:
        img_bytes = f.read()
      self.send_response(200)
      self.send_header("Content-Type", "image/png")
      self.send_header("Content-Length", str(len(img_bytes)))
      self.end_headers()
      self.wfile.write(img_bytes)
    elif self.path == "/api/status":
      with STATE_LOCK:
        self._send_json(200, dict(STATE))
    else:
      self.send_error(404)

  def do_POST(self):
    length = int(self.headers.get("Content-Length", 0))
    raw = self.rfile.read(length).decode("utf-8") if length else "{}"
    data = json.loads(raw)

    if self.path == "/api/browse":
      chosen = pick_folder_dialog(data.get("initial_dir", ""))
      self._send_json(200, {"folder": chosen})

    elif self.path == "/api/download":
      with STATE_LOCK:
        if STATE["status"] == "running":
          self._send_json(409, {"error": "A download is already in progress."})
          return

      url = data.get("url", "").strip()
      folder = data.get("folder", "").strip()
      if not folder:
        self._send_json(
            400, {"error": "Please specify a destination folder."}
        )
        return

      try:
        parse_hf_url(url)
      except ValueError as e:
        self._send_json(400, {"error": str(e)})
        return

      with STATE_LOCK:
        STATE["status"] = "running"
        STATE["logs"] = []
        STATE["error"] = ""

      threading.Thread(
          target=download_worker,
          args=(
              url,
              folder,
              bool(data.get("subfolder", True)),
              bool(data.get("extract_audio", False)),
              data.get("token", "").strip(),
          ),
          daemon=True,
      ).start()
      self._send_json(200, {"ok": True})

    elif self.path == "/api/open-folder":
      with STATE_LOCK:
        target = STATE.get("target_dir", "")
      open_folder_in_os(target)
      self._send_json(200, {"ok": True})

    elif self.path == "/api/shutdown":
      self._send_json(200, {"ok": True})
      threading.Thread(target=SERVER_REF.shutdown, daemon=True).start()

    else:
      self.send_error(404)


def find_free_port() -> int:
  with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
    s.bind(("127.0.0.1", 0))
    return s.getsockname()[1]


if __name__ == "__main__":
  port = find_free_port()
  SERVER_REF = ThreadingHTTPServer(("127.0.0.1", port), RequestHandler)
  url = f"http://127.0.0.1:{port}"
  threading.Timer(0.4, lambda: webbrowser.open(url)).start()
  SERVER_REF.serve_forever()