// Recent Copilot and Claude sessions at the foot of the sidebar. Click the
// header to close or open it; click a session to resume it in a new tab.

import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, run, notify, theme, home, appHome, checking, shared, setShared } from "herdr";

const BLOCK = "recent-sessions";
const COUNT = 8;
const HEADER = 30;
const ROW = 28;
const CLOSED = "recent-sessions.closed";

function age(ms) {
  const minutes = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (minutes < 60) return `${minutes}m`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)}h`;
  return `${Math.floor(minutes / 1440)}d`;
}

function folderName(cwd) {
  if (cwd === home()) return "~";
  const last = cwd.split("/").filter(Boolean).pop() ?? "/";
  return last.startsWith("scratch-") ? "scratch" : last;
}

export default class RecentSessions extends View {
  init(_props, cx) {
    this.sessions = null;
    this.error = null;
    this.sized = null;
    this.load(cx);
    cx.timer.every(15000, (cx) => {
      if (!shared(CLOSED)) this.load(cx);
    });
  }

  load(cx) {
    cx.spawn(async (cx) => {
      try {
        const r = await exec("python3", [`${appHome()}/mods/recent-sessions/sessions.py`, String(COUNT)]);
        if (r.code !== 0) throw new Error(r.stderr.trim());
        this.sessions = JSON.parse(r.stdout);
        this.error = null;
      } catch (e) {
        this.error = String(e.message ?? e);
      }
      cx.notify();
    });
  }

  fit() {
    const rows = shared(CLOSED) ? 0 : Math.max(1, this.sessions?.length ?? 1);
    const px = HEADER + (rows ? rows * ROW + 6 : 0);
    if (px === this.sized || checking()) return;
    this.sized = px;
    run("layout.resize", { id: BLOCK, px });
  }

  resume(s) {
    if (s.open) {
      notify({ title: "Already open", body: s.title });
      return;
    }
    const argv = s.tool === "claude" ? ["claude", "--resume", s.id] : ["copilot", `--resume=${s.id}`];
    run("tab.new", { folder: s.missing ? home() : s.cwd, argv });
  }

  render() {
    const t = theme();
    const closed = !!shared(CLOSED);
    this.fit();

    const header = h_flex()
      .id("rs-header")
      .h(HEADER)
      .flex_none()
      .px(12)
      .gap(6)
      .items_center()
      .border_t(1)
      .border_color(t.border)
      .cursor_pointer()
      .text_size(11)
      .font_semibold()
      .text_color(t.dim)
      .hover((s) => s.text_color(t.foreground))
      .on_click((_e, cx) => {
        setShared(CLOSED, !closed);
        if (closed) this.load(cx);
        cx.notify();
      })
      .child(svg(`mods/better-sidebar/icons/chevron-${closed ? "right" : "down"}.svg`).size(12).flex_none().text_color(t.dim))
      .child("Recent sessions");

    const note = (text) => div().h(ROW).px(12).flex().items_center().text_size(12).text_color(t.dim).child(div().truncate().child(text));

    const row = (s) =>
      h_flex()
        .id(`rs-${s.id}`)
        .h(ROW)
        .flex_none()
        .mx(6)
        .px(8)
        .gap(8)
        .rounded(7)
        .items_center()
        .cursor_pointer()
        .hover((st) => st.bg(t.hover))
        .on_click(() => this.resume(s))
        .child(svg(`icons/${s.tool}.svg`).size(13).flex_none().text_color(s.open ? t.accent : t.dim))
        .child(div().flex_1().min_w(0).truncate().text_size(12.5).text_color(t.foreground).child(s.title))
        .child(div().flex_none().max_w(110).truncate().text_size(11).text_color(t.dim).child(folderName(s.cwd)))
        .child(div().flex_none().text_size(11).text_color(t.dim).child(age(s.updated)));

    let body = [];
    if (!closed) {
      if (this.error) body = [note(`Couldn't read sessions: ${this.error}`)];
      else if (!this.sessions) body = [note("Loading…")];
      else if (!this.sessions.length) body = [note("No sessions yet")];
      else body = this.sessions.map(row);
    }

    return v_flex().size_full().overflow_hidden().child(header).children(body);
  }
}
