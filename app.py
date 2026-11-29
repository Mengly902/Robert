# -*- coding: utf-8 -*-
"""
TK Shop Voice Over - Khmer text-to-speech app (free)
Uses Microsoft Edge neural Khmer voices through the free `edge-tts` library.
Run:  python app.py   (or double-click Start.bat on Windows)
"""
import asyncio
import base64
import json
import os
import re
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
import urllib.request
import urllib.error

import shutil

import edge_tts

PORT = 5050
if getattr(sys, "frozen", False):          # running as TK_VoiceOver.exe
    BASE = Path(sys.executable).resolve().parent
    RES = Path(getattr(sys, "_MEIPASS", BASE))
else:                                      # running as python app.py
    BASE = RES = Path(__file__).resolve().parent
OUT = BASE / "VoiceOver_Output"
OUT.mkdir(exist_ok=True)
if not (BASE / "pronunciation.txt").exists() and (RES / "pronunciation.txt").exists():
    shutil.copy(RES / "pronunciation.txt", BASE / "pronunciation.txt")

VOICES = {
    "female": "km-KH-SreymomNeural",
    "male": "km-KH-PisethNeural",
}
MAX_CHARS = 5000
PRONOUNCE_FILE = BASE / "pronunciation.txt"
KEY_FILE = BASE / "gemini_key.txt"
GEMINI_MODEL = "gemini-3.8-flash-tts"
GEMINI_VOICES = {"Kore", "Aoede", "Leda", "Sulafat", "Achernar",
                 "Puck", "Charon", "Orus", "Achird", "Sadachbia"}
DEFAULT_STYLE = ("Speak natural Cambodian Khmer like a friendly, warm local shop owner "
                 "talking to customers. Relaxed, clear, a little cheerful, not robotic.")


def get_key():
    return KEY_FILE.read_text(encoding="utf-8").strip() if KEY_FILE.exists() else ""


def gemini_voice(text, voice, style, wav_path):
    key = get_key()
    if not key:
        raise ValueError("សូមដាក់ Gemini API key ជាមុនសិន (ក្នុងប្រអប់ 🔑 Gemini API key)។")
    body = {
        "contents": [{"role": "user", "parts": [{
            "text": text,
            "speech_metadata": {"style": style or DEFAULT_STYLE},
        }]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"voice": voice}},
        },
    }
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
        data=json.dumps(body).encode("utf-8"),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        print("Gemini error:", e.code, detail)
        if e.code == 429:
            raise ValueError("Gemini ប្រើអស់ចំនួនឥតគិតថ្លៃសម្រាប់ពេលនេះហើយ។ សូមរង់ចាំបន្តិច ឬប្រើសំឡេង Microsoft។ (Gemini free limit reached.)")
        if e.code in (400, 401, 403):
            raise ValueError("Gemini API key មិនត្រឹមត្រូវ ឬមិនទាន់បើកប្រើ។ សូមពិនិត្យ key ម្តងទៀត។ (" + str(e.code) + ")")
        raise
    part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
    audio = base64.b64decode(part["data"])
    if not audio.startswith(b"RIFF"):          # raw PCM -> wrap in a WAV header
        import io, wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(audio)
        audio = buf.getvalue()
    wav_path.write_bytes(audio)


def apply_pronunciation(text):
    """Swap words the Khmer voice reads badly (e.g. TK Shop, LED).
    Edit pronunciation.txt: one rule per line, like  TK Shop = ធីខេ សប"""
    if not PRONOUNCE_FILE.exists():
        return text
    for line in PRONOUNCE_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        src, dst = (x.strip() for x in line.split("=", 1))
        if src:
            text = re.sub(re.escape(src), dst, text, flags=re.IGNORECASE)
    return text


def signed(value, unit):
    v = int(round(float(value)))
    return f"{'+' if v >= 0 else ''}{v}{unit}"


async def _make_voice(text, voice, rate, pitch, volume, mp3_path, srt_path):
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume=volume)
    subs = edge_tts.SubMaker()
    with open(mp3_path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                subs.feed(chunk)
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write(subs.get_srt())


def make_voice(data):
    text = (data.get("text") or "").strip()
    if not text:
        raise ValueError("សូមសរសេរអត្ថបទជាមុនសិន។ (Please type some text.)")
    if len(text) > MAX_CHARS:
        raise ValueError(f"អត្ថបទវែងពេក (លើស {MAX_CHARS} តួ)។ សូមកាត់ជាផ្នែកៗ។")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if data.get("engine") == "gemini":
        gv = data.get("gvoice", "Kore")
        gv = gv if gv in GEMINI_VOICES else "Kore"
        name = f"TK_{stamp}_gemini-{gv}"
        wav = OUT / f"{name}.wav"
        gemini_voice(text, gv, (data.get("style") or "").strip(), wav)
        (OUT / f"{name}.txt").write_text(text, encoding="utf-8")
        return {"name": name, "audio": f"/out/{name}.wav", "srt": None}

    gender = data.get("voice", "female")
    voice = VOICES.get(gender, VOICES["female"])
    rate = signed(data.get("rate", 0), "%")
    pitch = signed(data.get("pitch", 0), "Hz")
    volume = signed(data.get("volume", 0), "%")

    name = f"TK_{stamp}_{gender}"
    mp3 = OUT / f"{name}.mp3"
    srt = OUT / f"{name}.srt"
    txt = OUT / f"{name}.txt"

    asyncio.run(_make_voice(apply_pronunciation(text), voice, rate, pitch, volume, mp3, srt))
    if not mp3.exists() or mp3.stat().st_size == 0:
        raise RuntimeError("no audio")
    txt.write_text(text, encoding="utf-8")
    return {"name": name, "audio": f"/out/{name}.mp3", "srt": f"/out/{name}.srt"}


def history():
    items = []
    files = list(OUT.glob("TK_*.mp3")) + list(OUT.glob("TK_*.wav"))
    for f in sorted(files, key=lambda x: x.stem, reverse=True)[:50]:
        name = f.stem
        txt = OUT / f"{name}.txt"
        preview = txt.read_text(encoding="utf-8")[:90] if txt.exists() else ""
        has_srt = (OUT / f"{name}.srt").exists()
        items.append({
            "name": name,
            "audio": f"/out/{f.name}",
            "srt": f"/out/{name}.srt" if has_srt else None,
            "text": preview,
            "kb": round(f.stat().st_size / 1024),
        })
    return items


def open_folder():
    if sys.platform.startswith("win"):
        os.startfile(str(OUT))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(OUT)])
    else:
        subprocess.Popen(["xdg-open", str(OUT)])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            html = (RES / "index.html").read_text(encoding="utf-8")
            return self._send(200, html, "text/html; charset=utf-8")
        if url.path == "/api/settings":
            return self._send(200, {"hasKey": bool(get_key()), "style": DEFAULT_STYLE})
        if url.path == "/api/history":
            return self._send(200, history())
        if url.path.startswith("/out/"):
            fname = unquote(url.path[5:])
            if not re.fullmatch(r"TK_[0-9_]+_(female|male|gemini-[A-Za-z]+)\.(mp3|wav|srt|txt)", fname):
                return self._send(404, {"error": "not found"})
            f = OUT / fname
            if not f.exists():
                return self._send(404, {"error": "not found"})
            ctype = {"mp3": "audio/mpeg", "wav": "audio/wav", "srt": "text/plain; charset=utf-8",
                     "txt": "text/plain; charset=utf-8"}[fname.rsplit(".", 1)[1]]
            extra = {}
            if "dl" in parse_qs(url.query):
                extra["Content-Disposition"] = f'attachment; filename="{fname}"'
            return self._send(200, f.read_bytes(), ctype, extra)
        self._send(404, {"error": "not found"})

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            data = {}
        if url.path == "/api/tts":
            try:
                return self._send(200, make_voice(data))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:  # network / service problems
                print("TTS error:", repr(e))
                return self._send(500, {"error": "មិនអាចបង្កើតសំឡេងបានទេ។ សូមពិនិត្យអ៊ីនធឺណិត ហើយសាកម្តងទៀត។ (Check your internet and try again.)"})
        if url.path == "/api/key":
            KEY_FILE.write_text((data.get("key") or "").strip(), encoding="utf-8")
            return self._send(200, {"hasKey": bool(get_key())})
        if url.path == "/api/open-folder":
            open_folder()
            return self._send(200, {"ok": True})
        self._send(404, {"error": "not found"})


def main():
    if sys.platform.startswith("win"):
        os.system("title TK Shop Voice Over")
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    link = f"http://127.0.0.1:{PORT}"
    print("=" * 50)
    print(" TK Shop Voice Over is running")
    print(f" Open: {link}")
    print(f" Files saved in: {OUT}")
    print(" Close this window to stop the app.")
    print("=" * 50)
    if not os.environ.get("TK_NO_BROWSER"):
        threading.Timer(1.0, lambda: webbrowser.open(link)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
