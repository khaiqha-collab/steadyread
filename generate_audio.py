#!/usr/bin/env python3
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HTML_SRC = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/438659b3-c16d-45e6-9877-f5276fbc412e/driftless_reader.html"
ART_DIR = "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/438659b3-c16d-45e6-9877-f5276fbc412e"
OUT_DIR = "/home/antigravity/driftless/audio"
TTS_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent"

VOICE_CAST = {
    "attic-signal": {
        "voice": "Sulafat",
        "narrator": "Maya",
        "direction": (
            "Read this aloud calmly, warmly, and with gentle mystery—like a cozy storyteller "
            "reading a neighborhood detective story to a preteen. Keep a relaxed, clear pace "
            "with soft pauses between sentences."
        ),
        "sample_wav": ("a1", "attic_signal_sample.wav"),
    },
    "snack-bot": {
        "voice": "Zephyr",
        "narrator": "Ziggy",
        "direction": (
            "Read this aloud with bright, playful, cheeky energy—like a fun sci-fi audiobook "
            "narrator reading to a 10-year-old. Clear pace with gentle pauses between sentences."
        ),
        "sample_wav": ("s1", "snack_bot_sample.wav"),
    },
    "midnight-octopi": {
        "voice": "Enceladus",
        "narrator": "Devon",
        "direction": (
            "Read this aloud with warm, curious, fascinated nature-documentary energy—like a cool "
            "aquarium guide sharing a secret with a 10-year-old. Clear, relaxed pace with gentle pauses."
        ),
        "sample_wav": ("o1", "tank_4_sample.wav"),
    },
    "buzzer-beater": {
        "voice": "Achird",
        "narrator": "Coach Sam",
        "direction": (
            "Read this aloud warmly, calmly, and naturally like a friendly older sibling or favorite "
            "coach reading a great basketball story to a 10-year-old. Keep a relaxed, clear pace "
            "with gentle pauses between sentences, zero robotic cadence, and genuine warmth."
        ),
        "sample_wav": ("b1", "coach_sam_sample.wav"),
    },
    "lucky-sock": {
        "voice": "Puck",
        "narrator": "Leo",
        "direction": (
            "Read this aloud with upbeat, friendly, lightly funny energy—like a fun older teammate "
            "telling a story to a 10-year-old. Keep a relaxed, clear pace with gentle pauses between sentences."
        ),
        "sample_wav": ("l1", "lucky_sock_sample.wav"),
    },
}


def extract_stories():
    html = open(HTML_SRC, "r", encoding="utf-8").read()
    m = re.search(r"const STORIES = (\[.*?\n    \]);", html, re.S)
    if not m:
        raise RuntimeError("Could not find STORIES array in HTML")
    js_expr = f"console.log(JSON.stringify({m.group(1)}));"
    out = subprocess.check_output(["node", "-e", js_expr], text=True)
    return json.loads(out)


def wav_to_mp3(wav_path, mp3_path):
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", wav_path,
            "-ac", "1",
            "-ar", "24000",
            "-b:a", "64k",
            mp3_path,
        ]
    )


def pcm_to_mp3(pcm_bytes, mp3_path):
    import wave
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        wav_path = tf.name
    try:
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm_bytes)
        wav_to_mp3(wav_path, mp3_path)
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


def synthesize(api_key, voice_name, direction, script, retries=4):
    payload = {
        "contents": [{"parts": [{"text": f"{direction}\n\n{script}"}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_name}
                }
            },
        },
    }
    data_bytes = json.dumps(payload).encode("utf-8")
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            TTS_URL,
            data=data_bytes,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                resp_json = json.loads(resp.read().decode("utf-8"))
            inline = resp_json["candidates"][0]["content"]["parts"][0]["inlineData"]
            return base64.b64decode(inline["data"])
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="ignore")[:300]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                wait = 3 * attempt
                print(f"  Retry {attempt} after HTTP {e.code} (waiting {wait}s)...", flush=True)
                time.sleep(wait)
                continue
            raise RuntimeError(f"HTTP {e.code}: {body}") from e
        except Exception as e:
            if attempt < retries:
                wait = 3 * attempt
                print(f"  Retry {attempt} after {type(e).__name__}: {e} (waiting {wait}s)...", flush=True)
                time.sleep(wait)
                continue
            raise


def main():
    api_key = os.environ.get("GEMINI_RAW_KEY", "")
    if not api_key:
        print("ERROR: GEMINI_RAW_KEY is not set.", file=sys.stderr)
        sys.exit(1)

    stories = extract_stories()
    os.makedirs(OUT_DIR, exist_ok=True)
    total = sum(len(s["nodes"]) for s in stories)
    done = 0

    for story in stories:
        sid = story["id"]
        cast = VOICE_CAST[sid]
        story_dir = os.path.join(OUT_DIR, sid)
        os.makedirs(story_dir, exist_ok=True)
        sample_node, sample_fname = cast["sample_wav"]
        sample_wav_path = os.path.join(ART_DIR, sample_fname)

        for nid, node in story["nodes"].items():
            mp3_path = os.path.join(story_dir, f"{nid}.mp3")
            done += 1
            if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 1000:
                print(f"[{done}/{total}] SKIP {sid}/{nid}.mp3 (already exists)", flush=True)
                continue

            if nid == sample_node and os.path.exists(sample_wav_path):
                wav_to_mp3(sample_wav_path, mp3_path)
                sz = os.path.getsize(mp3_path)
                print(f"[{done}/{total}] REUSE {sid}/{nid}.mp3 from sample ({sz} bytes)", flush=True)
                continue

            script = " ".join(node["sentences"])
            print(f"[{done}/{total}] GEN {sid}/{nid}.mp3 ({cast['narrator']} / {cast['voice']})...", flush=True)
            pcm = synthesize(api_key, cast["voice"], cast["direction"], script)
            pcm_to_mp3(pcm, mp3_path)
            sz = os.path.getsize(mp3_path)
            print(f"  -> OK ({sz} bytes)", flush=True)
            time.sleep(0.4)

    print("ALL DONE!", flush=True)


if __name__ == "__main__":
    main()
