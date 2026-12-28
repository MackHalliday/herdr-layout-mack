// Read aloud: a tab-bar play/pause and 1×/2× toggle that speaks the last Copilot, Claude or Pi
// reply in the focused pane (or the tab's agent) through ~/.copilot/tts/speakctl.py (local Kokoro).
import { View, div, svg } from "gpui-kit";
import { h_flex } from "gpui-base";
import { exec, agents, focused, theme, notify, checking, home } from "herdr";

const PY = home() + "/.copilot/tts/.venv/bin/python";
const CTL = home() + "/.copilot/tts/speakctl.py";
const SPIN = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];
const SPEEDS = [1, 1.25, 1.5, 1.75, 2];
const stop = (_e, cx) => cx.stop_propagation();

function target() {
  const f = focused() ?? {}, all = agents() ?? [];
  const ok = (a) => /copilot|claude|\bpi\b/.test(String(a.app ?? "").toLowerCase());
  const here = all.find((a) => a.address === f.terminal && ok(a));
  if (here) return here.address;
  return all.find((a) => a.tab === f.tab && ok(a))?.address ?? null;
}

export default class ReadAloud extends View {
  init(_props, cx) {
    this.state = "idle"; this.speed = 1; this.loading = false;
    if (checking()) return;
    this.call(cx, ["status"]);
    cx.timer.every(1000, (cx) => { if (this.state === "playing" && !this.loading) this.call(cx, ["status"], true); });
  }

  call(cx, args, quiet = false) {
    cx.spawn(async (cx) => {
      try {
        const r = await exec(PY, [CTL, ...args], { timeout: 120000 });
        const out = JSON.parse((r.stdout || "").trim().split("\n").pop() || "{}");
        if (out.error) { if (!quiet) notify({ title: "Read aloud", body: out.error, level: "warning", timeout: 4000 }); }
        else { if (out.state) this.state = out.state; if (out.speed) this.speed = out.speed; }
      } catch (e) {
        if (!quiet) notify({ title: "Read aloud", body: String(e?.message ?? e), level: "error", timeout: 4000 });
      }
      this.loading = false;
      cx.notify();
    });
  }

  toggle(cx) {
    if (this.loading) return;
    if (this.state === "playing") { this.state = "paused"; return this.call(cx, ["pause"]); }
    if (this.state === "paused") { this.state = "playing"; return this.call(cx, ["resume"]); }
    const addr = target();
    if (!addr) return notify({ title: "Read aloud", body: "No Copilot, Claude or Pi agent in this tab.", level: "warning", timeout: 3000 });
    this.loading = true; cx.notify();
    this.call(cx, ["play", addr]);
  }

  render(_cx) {
    const t = theme(), playing = this.state === "playing", paused = this.state === "paused", fast = this.speed !== 1;
    const label = this.loading ? "Loading" : playing ? "Pause" : paused ? "Resume" : "Listen";
    const icon = this.loading
      ? div().w(12).text_size(12).text_color(t.accent).frames(SPIN, 90)
      : svg(`mods/read-aloud/${playing ? "pause" : "play"}.svg`).size(11).flex_none().text_color(playing ? t.accent : t.muted);
    const seg = (id) => h_flex().id(id).h_full().items_center().gap(6).hover((s) => s.bg(t.hover)).on_mouse_down("left", stop);
    return h_flex().size_full().pr(8).items_center().justify_end().bg(t.chrome).border_b(1).border_color(t.border)
      .child(h_flex().h(26).flex_none().items_center().rounded(6).overflow_hidden().border_1().border_color(t.border)
        .text_size(12).bg(playing || paused || this.loading ? t.selected : t.chrome)
        .child(seg("ra-play").pl(9).pr(10).text_color(playing ? t.foreground : t.muted)
          .on_click((_e, cx) => { cx.stop_propagation(); this.toggle(cx); })
          .child(icon).child(label))
        .when(playing || paused, (el) => el
          .child(div().w(1).h(14).bg(t.border))
          .child(seg("ra-stop").px(9).text_color(t.muted)
            .on_click((_e, cx) => { cx.stop_propagation(); this.state = "idle"; cx.notify(); this.call(cx, ["stop"]); })
            .child(svg("mods/read-aloud/stop.svg").size(10).flex_none())))
        .child(div().w(1).h(14).bg(t.border))
        .child(seg("ra-speed").w(44).justify_center().text_color(fast ? t.accent : t.dim)
          .when(fast, (el) => el.font_semibold())
          .on_click((_e, cx) => {
            cx.stop_propagation();
            const s = SPEEDS[(Math.max(SPEEDS.indexOf(this.speed), 0) + 1) % SPEEDS.length];
            this.speed = s; cx.notify(); this.call(cx, ["speed", String(s)]);
          })
          .child(`${this.speed}×`)));
  }
}
