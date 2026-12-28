"""Read-aloud controller for the Herdr read-aloud button.

  speakctl.py play <terminal>   speak the last Copilot/Claude/Pi reply in that Herdr terminal (e.g. t26)
  speakctl.py pause | resume | stop
  speakctl.py speed <1|2>       set playback rate; restarts the current reply at that rate
  speakctl.py status            prints {"state": "idle|playing|paused", "speed": 1}

`play` returns at once and starts a background worker that synthesizes the reply with Kokoro
a few sentences at a time and plays each chunk with afplay as soon as it is ready, so speech
starts after the first chunk instead of after the whole reply. The worker also applies
pause/resume (SIGSTOP/SIGCONT on afplay) and speed (afplay's rate) from state.json.
"""
import glob, json, os, queue, re, shutil, signal, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
COPILOT = os.path.expanduser("~/.copilot")
CLAUDE = os.path.expanduser("~/.claude")
PI = os.path.expanduser("~/.pi/agent")
STATE = os.path.join(HERE, "state.json")
TEXT = os.path.join(HERE, "text.txt")
CHUNKS = os.path.join(HERE, "chunks")
FIRST_CHARS = 35
NEXT_CHARS = 300
VOICE = os.environ.get("SPEAK_VOICE", "am_michael")
VOICE_SPEED = float(os.environ.get("SPEAK_SPEED", "1.2"))
MAX_CHARS = int(os.environ.get("SPEAK_MAX_CHARS", "6000"))
HC = os.path.expanduser("~/.local/bin/hc")


def load():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"speed": 1}


def save(s):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f)
    os.replace(tmp, STATE)


def worker_alive(pid):
    if not pid:
        return False
    r = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True)
    return "_worker" in r.stdout


def kill(s):
    pid = s.get("worker")
    if worker_alive(pid):
        for sig in (signal.SIGCONT, signal.SIGTERM):
            try:
                os.killpg(pid, sig)
            except ProcessLookupError:
                pass
    s["worker"] = None
    s["paused"] = False
    shutil.rmtree(CHUNKS, ignore_errors=True)


def child_pids(pid):
    table = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True).stdout
    rows = [l.split() for l in table.splitlines() if l.strip()]
    out, todo = [str(pid)], [str(pid)]
    while todo:
        cur = todo.pop()
        kids = [p for p, pp in rows if pp == cur and p not in out]
        out += kids
        todo += kids
    return out


def newest(paths):
    paths = [p for p in paths if os.path.isfile(p)]
    return max(paths, key=os.path.getmtime) if paths else None


def copilot_file(pids, _cwd):
    root = os.path.join(COPILOT, "session-state")
    for d in os.listdir(root):
        for pid in pids:
            if os.path.exists(os.path.join(root, d, f"inuse.{pid}.lock")):
                return os.path.join(root, d, "events.jsonl")
    return None


def claude_file(pids, cwd):
    for pid in pids:
        try:
            sid = json.load(open(os.path.join(CLAUDE, "sessions", f"{pid}.json")))["sessionId"]
        except (OSError, ValueError, KeyError):
            continue
        hit = glob.glob(os.path.join(CLAUDE, "projects", "*", f"{sid}.jsonl"))
        if hit:
            return hit[0]
    enc = re.sub(r"[^A-Za-z0-9]", "-", cwd or "")
    return newest(glob.glob(os.path.join(CLAUDE, "projects", enc, "*.jsonl")))


def pi_file(_pids, cwd):
    enc = "--" + (cwd or "").strip("/").replace("/", "-") + "--"
    return newest(glob.glob(os.path.join(PI, "sessions", enc, "*.jsonl")))


FINDERS = {"copilot": copilot_file, "claude": claude_file, "pi": pi_file}


def session_file(terminal):
    """(app, transcript path) for the agent running in that Herdr terminal."""
    try:
        info = json.loads(subprocess.run([HC, "get", terminal], capture_output=True, text=True).stdout)
    except ValueError:
        return None, None
    fg = info.get("foreground") or {}
    app = str((info.get("status") or {}).get("app") or fg.get("name") or "").lower()
    kind = next((k for k in FINDERS if k in app), None)
    if not kind or not fg.get("pid"):
        return kind, None
    return kind, FINDERS[kind](child_pids(fg["pid"]), fg.get("cwd") or info.get("cwd"))


def entry_text(kind, e):
    if kind == "copilot":
        return (e.get("data") or {}).get("content") or "" if e.get("type") == "assistant.message" else ""
    m = e.get("message") or {}
    if m.get("role") != "assistant" or (kind == "claude" and e.get("isSidechain")):
        return ""
    c = m.get("content")
    if isinstance(c, str):
        return c
    return "\n".join(b.get("text", "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")


def last_reply(kind, path):
    """The final assistant message with text in the transcript."""
    if not os.path.isfile(path):
        return ""
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 4_000_000))
        lines = f.read().decode("utf-8", "ignore").splitlines()
    for line in reversed(lines):
        try:
            text = entry_text(kind, json.loads(line))
        except (ValueError, AttributeError):
            continue
        if text.strip():
            return text
    return ""


def speakable(md):
    t = re.sub(r"```.*?```", " (code omitted) ", md, flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+", "", t, flags=re.M)
    t = re.sub(r"^\s*\|?[-:| ]+\|?\s*$", "", t, flags=re.M)
    t = t.replace("|", ", ")
    t = re.sub(r"[*_~]{1,3}([^*_~]+)[*_~]{1,3}", r"\1", t)
    t = re.sub(r"https?://\S+", "link", t)
    t = re.sub(r"\s*\n\s*", ". ", t)
    t = re.sub(r"(\.\s*){2,}", ". ", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" .")
    if len(t) > MAX_CHARS:
        t = t[:MAX_CHARS].rsplit(" ", 1)[0] + ". The rest is on screen."
    return t


def split_chunks(text):
    """Clause groups that start tiny and grow 1.5x, so each chunk is synthesized
    (~0.035s/char) before the previous one (~0.06s/char of audio) finishes playing."""
    parts = re.split(r"(?<=[.!?,;:])\s+", text)
    chunks, cur, limit = [], "", FIRST_CHARS
    while parts:
        part = parts.pop(0)
        room = limit - len(cur)
        if len(part) > room + limit // 2 and " " in part[:room + limit // 2]:
            # clause too long for this chunk: cut it at a word boundary
            cut = part.rfind(" ", 0, max(room, 1) + limit // 2)
            if cut > 0:
                parts.insert(0, part[cut + 1:])
                part = part[:cut]
        cur = f"{cur} {part}".strip()
        if len(cur) >= limit:
            chunks.append(cur)
            cur, limit = "", min(NEXT_CHARS, int(limit * 1.5))
    if cur:
        chunks.append(cur)
    return chunks


def produce(chunks, q):
    import soundfile as sf
    from kokoro_onnx import Kokoro
    try:
        k = Kokoro(os.path.join(HERE, "kokoro-v1.0.onnx"), os.path.join(HERE, "voices-v1.0.bin"))
        for i, text in enumerate(chunks):
            samples, rate = k.create(text, voice=VOICE, speed=VOICE_SPEED, lang="en-us")
            path = os.path.join(CHUNKS, f"{i:04d}.wav")
            sf.write(path + ".part", samples, rate, format="WAV")
            os.replace(path + ".part", path)
            q.put(path)
    finally:
        q.put(None)


def play_file(path):
    """Play one chunk, following pause/resume/speed changes made in state.json."""
    rate, proc, stopped = None, None, False
    while True:
        s = load()
        if s.get("worker") != os.getpid():
            if proc:
                proc.kill()
            return False
        want = s.get("speed", 1)
        if proc and want != rate:
            proc.kill()
            proc.wait()
            proc, stopped = None, False
        if not proc:
            rate = want
            proc = subprocess.Popen(["afplay", "-r", str(rate), "-q", "1", path],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        paused = bool(s.get("paused"))
        if paused != stopped:
            proc.send_signal(signal.SIGSTOP if paused else signal.SIGCONT)
            stopped = paused
        if proc.poll() is not None:
            return True
        time.sleep(0.1)


def worker():
    with open(TEXT) as f:
        chunks = split_chunks(f.read())
    os.makedirs(CHUNKS, exist_ok=True)
    q = queue.Queue()
    threading.Thread(target=produce, args=(chunks, q), daemon=True).start()
    while True:
        path = q.get()
        if path is None or not play_file(path):
            break
        os.remove(path)
    if load().get("worker") == os.getpid():
        s = load()
        s["worker"], s["paused"] = None, False
        save(s)
        shutil.rmtree(CHUNKS, ignore_errors=True)


def main(argv):
    cmd = argv[0] if argv else "status"
    s = load()
    alive = worker_alive(s.get("worker"))
    if cmd == "play":
        kill(s)
        save(s)
        kind, path = session_file(argv[1]) if len(argv) > 1 else (None, None)
        if not path:
            return {"error": "No Copilot, Claude or Pi session found in that terminal."}
        text = speakable(last_reply(kind, path))
        if not text:
            return {"error": "No reply to read yet."}
        with open(TEXT, "w") as f:
            f.write(text)
        log = open(os.path.join(HERE, "worker.log"), "w")
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_worker"],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                             start_new_session=True)
        s["worker"], s["paused"] = p.pid, False
        alive = True
    elif cmd == "pause" and alive:
        s["paused"] = True
    elif cmd == "resume" and alive:
        s["paused"] = False
    elif cmd == "stop":
        kill(s)
        alive = False
    elif cmd == "speed":
        try:
            s["speed"] = min(max(float(argv[1]), 0.5), 2.0)
        except (IndexError, ValueError):
            s["speed"] = 1.0
    elif cmd == "_worker":
        return worker()
    if not alive:
        s["worker"], s["paused"] = None, False
    save(s)
    state = "idle" if not alive else "paused" if s.get("paused") else "playing"
    return {"state": state, "speed": s.get("speed", 1)}


if __name__ == "__main__":
    try:
        print(json.dumps(main(sys.argv[1:])))
    except Exception as e:
        print(json.dumps({"error": str(e)}))
