"""Speak text with Kokoro (local neural TTS). Usage: kokoro_say.py VOICE SPEED < text"""
import os, subprocess, sys, tempfile
import soundfile as sf
from kokoro_onnx import Kokoro

HERE = os.path.dirname(os.path.abspath(__file__))
voice = sys.argv[1] if len(sys.argv) > 1 else "am_michael"
speed = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
text = sys.stdin.read().strip()
if text:
    k = Kokoro(os.path.join(HERE, "kokoro-v1.0.onnx"), os.path.join(HERE, "voices-v1.0.bin"))
    samples, rate = k.create(text, voice=voice, speed=speed, lang="en-us")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        sf.write(f.name, samples, rate)
    try:
        subprocess.run(["afplay", f.name])
    finally:
        os.unlink(f.name)
