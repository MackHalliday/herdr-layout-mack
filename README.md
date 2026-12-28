# My Herdr layout

My [Herdr](https://herdr.dev) desktop app setup on macOS. Screenshots use demo data.

![Sidebar with recent sessions, Listen button and toolbar](screenshots/overview.png)

![Same layout with the skillshare panel open](screenshots/skillshare.png)

## What's in it

- **Recent sessions** (`mods/recent-sessions`): bottom of the sidebar. Lists the last 8 Copilot CLI and Claude Code sessions. Click one to resume it in a new tab. Click the header to close the panel.
- **Listen** (`mods/read-aloud`, `tts/`): reads the agent's last reply aloud, with play/pause, stop and speed controls.
- **skillshare panel**: from [skillshare](https://github.com/runkids/skillshare). Not copied here; install it separately, including its Herdr mod.
- **Layout** (`layouts/main-skillshare.json`): a copy of Herdr's `main` layout without the agent usage block.
- `settings.json` and `keys.json`: app settings and key bindings.

## Restore

Back up `~/.config/herdr-app` first, because this overwrites files. Then, from this repo:

```sh
A=~/.config/herdr-app
mkdir -p "$A/layouts" "$A/mods" ~/.copilot/tts
cp layouts/main-skillshare.json "$A/layouts/"
cp -R mods/recent-sessions mods/read-aloud "$A/mods/"
cp settings.json keys.json "$A/"
cp tts/*.py ~/.copilot/tts/
```

Install skillshare and its mod, then switch layouts:

```sh
herdr-app do layout.switch '{"name":"main-skillshare"}'
```

### Voice setup for Listen

```sh
cd ~/.copilot/tts
python3 -m venv .venv
.venv/bin/pip install kokoro-onnx soundfile
```

Download `kokoro-v1.0.onnx` and `voices-v1.0.bin` from the [kokoro-onnx](https://github.com/thewh1teagle/kokoro-onnx) releases into `~/.copilot/tts`. Playback uses macOS `afplay`, and the scripts expect Herdr's `hc` at `~/.local/bin/hc`.
