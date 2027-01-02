// SPDX-FileCopyrightText: 2027 Sharon (crs2007)
// SPDX-License-Identifier: MIT
//
// Dashboard card with the health of the network: one score, what it is made of, what is wrong and what to
// do about it. The integration judges (health/); this only shows it. Described in docs/card-design.md.
//
// Names come from the devices: always add them as text, never as HTML.

import { DOCUMENTATION, LiveCard, WARNING, html, icon, pageText, separate, svg } from "./cards.js";
import { ICONS, interfaceReady } from "./device-icons.js";

const TYPE = "grandstream-health-card";
const SHOWN = 3; // problems, before "2 more"
const HOUR = 3600;
const WEEK = 7 * 24 * HOUR;
const BANDS = { 1: "2.4 GHz", 2: "5 GHz" }; // radios, as the access points number them

const CHECK =
  "M12 2A10 10 0 1 0 12 22A10 10 0 1 0 12 2ZM10.500 16.500L6 12L7.400 10.600L10.500 13.700L16.600 7.600L18 9Z";
const SERIOUS = "M8 2H16L22 8V16L16 22H8L2 16V8ZM11 7V13H13V7ZM11 15V17H13V15Z";
const CHEVRON = "M7 9L12 14L17 9L18.400 10.400L12 16.800L5.600 10.400Z";

const LEVELS = { good: CHECK, fair: WARNING, poor: SERIOUS };
const levelOf = (score) => (score >= 80 ? "good" : score >= 50 ? "fair" : "poor");

const STYLES = `
  .map-title { font-size: 11px; line-height: 16px; letter-spacing: .1em; text-transform: uppercase; color: var(--faint); overflow-wrap: anywhere; }
  .level { display: flex; align-items: center; gap: 6px; }
  .level svg { flex: none; width: 1em; height: 1em; }
  .good { color: var(--good); } .fair { color: var(--warn); } .poor { color: var(--danger); }
  .headline.level.fair { color: var(--warn); } .headline.level.poor { color: var(--danger); }
  .week { display: flex; align-items: center; gap: 2px; margin-inline-start: auto; font-size: 12px; line-height: 18px; color: var(--action); white-space: nowrap; }
  .bottom-row { display: flex; flex-wrap: wrap; gap: 0 12px; min-height: 18px; }
  .chevron { flex: none; width: 16px; height: 16px; }
  [aria-expanded="true"] .chevron { transform: rotate(180deg); }

  .parts { display: flex; flex-wrap: wrap; gap: 8px; }
  .part { flex: 1 1 84px; min-width: 0; box-sizing: border-box; padding: 8px 10px; background: var(--panel); border: 1px solid var(--line); border-radius: 12px; }
  .part:hover, .finding:hover { background: var(--line); }
  .part[aria-expanded="true"], .finding[aria-expanded="true"] { box-shadow: inset 0 0 0 1px var(--action); }
  .part .name { font-size: 12px; line-height: 16px; color: var(--soft); overflow-wrap: anywhere; }
  .part .score { font-size: 20px; line-height: 25px; font-weight: 800; font-variant-numeric: tabular-nums; }
  .part .level { font-size: 12px; line-height: 16px; font-weight: 700; gap: 4px; }

  .rows { display: flex; flex-direction: column; gap: 6px; margin: 0; padding: 0; list-style: none; }
  .row { display: flex; align-items: baseline; justify-content: space-between; gap: 2px 12px; }
  .row .level { flex: none; align-self: flex-start; gap: 4px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .row .channel { flex: none; font-variant-numeric: tabular-nums; }
  .soft { font-size: 12px; line-height: 17px; color: var(--soft); }
  .box .heading { font-weight: 700; }

  .findings { display: flex; flex-direction: column; gap: 8px; }
  .finding {
    box-sizing: border-box; width: 100%; min-height: 40px; display: flex; align-items: center; gap: 8px; padding: 8px 12px;
    font-size: 13px; line-height: 18px; font-weight: 600; background: var(--panel); border: 1px solid var(--line); border-radius: 12px;
  }
  .finding > svg:first-child { flex: none; width: 18px; height: 18px; }
  .finding > span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .finding .chevron { color: var(--faint); }
  .more { align-self: flex-start; min-height: 32px; padding: 0 12px; font-size: 13px; font-weight: 700; color: var(--action); border-radius: 16px; }
  .more:hover { background: var(--panel); }
  .box p { margin: 0; overflow-wrap: anywhere; }
  .box ol { margin: 0; padding: 0; padding-inline-start: 20px; display: flex; flex-direction: column; gap: 4px; overflow-wrap: anywhere; }
  .fine { padding: 0 2px; font-size: 13px; line-height: 19px; }

  /* Time runs from left to right in every language, like in the charts of Home Assistant. */
  .chart { direction: ltr; display: grid; grid-template-columns: auto 1fr; gap: 4px 6px; font-size: 10px; line-height: 12px; color: var(--faint); font-variant-numeric: tabular-nums; }
  .scale { display: flex; flex-direction: column; justify-content: space-between; margin-block: -6px; text-align: right; }
  .plot { position: relative; height: 96px; border-radius: 2px; cursor: crosshair; touch-action: pan-y; }
  .plot svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .plot path { fill: none; vector-effect: non-scaling-stroke; }
  .plot .grid { stroke: var(--line); stroke-width: 1; }
  .plot .line { stroke: var(--action); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
  .cross { position: absolute; inset-block: 0; width: 1px; margin-left: -.5px; background: var(--faint); pointer-events: none; }
  .dot { position: absolute; width: 8px; height: 8px; margin: -6px; border: 2px solid var(--panel); border-radius: 50%; background: var(--action); pointer-events: none; }
  .tip {
    position: absolute; bottom: calc(100% + 4px); width: max-content; padding: 4px 8px; pointer-events: none; z-index: 1;
    font-size: 12px; line-height: 16px; color: var(--text); background: var(--card); border: 1px solid var(--faint); border-radius: 8px;
  }
  .tip .level { font-weight: 700; gap: 4px; }
  .days { grid-column: 2; position: relative; height: 12px; }
  .days span { position: absolute; transform: translateX(-50%); white-space: nowrap; }
`;

/** Turn the little Markdown of our own texts into elements: bold, numbered lists and paragraphs. */
const drawMarkdown = (text) => {
  const inline = (line) =>
    line
      .replace(/[\d.,]+ Mbit\/s/g, "\u2066$&\u2069") // keeps its order in Hebrew
      .split("**")
      .map((part, i) => (i % 2 ? html("b", {}, part) : part));
  const number = /^\d+\. /;
  // A list can follow the line above it without an empty line.
  return text.split(/\n\n|\n(?=1\. )/).map((block) =>
    number.test(block)
      ? html("ol", {}, block.split("\n").map((line) => html("li", {}, inline(line.replace(number, "")))))
      : html("p", {}, inline(block)),
  );
};

/** At 2.4 GHz, neighbouring channels disturb each other too. At 5 GHz it depends on a width we don't know. */
const overlaps = (radio, one, other) => (radio === "1" ? Math.abs(one - other) < 5 : one === other);

class GrandstreamHealthCard extends LiveCard {
  static getStubConfig() {
    return {};
  }

  static getConfigForm() {
    return {
      schema: [{ name: "title", selector: { text: {} } }],
      computeLabel: (field) => pageText(field.name),
    };
  }

  constructor() {
    super(STYLES);
  }

  setConfig(config) {
    if (config.title != null && typeof config.title !== "string") throw new Error("title must be a text");
    this._config = config;
    this._follow();
    this._render();
  }

  getCardSize() {
    return 5;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _command() {
    return { type: "grandstream/subscribe_health" };
  }

  _isChanged(before, hass) {
    return (
      !before ||
      (this._loading && before.localize !== hass.localize) ||
      (this._state?.devices ?? []).some(({ device_id: id }) => before.devices?.[id] !== hass.devices?.[id])
    );
  }

  _draw() {
    const title = html("div", { class: "map-title", dir: "auto" }, this._config.title || this._text("healthTitle"));
    if (!this._state) return [title, html("div", { class: "headline idle" }, this._text("loading"))];
    if (!this._state.devices.length) return [title, html("div", { class: "hint" }, this._text("mapEmpty"))];
    return [
      this._drawHeader(title),
      this._open === "week" && this._drawWeek(),
      this._drawWarnings(),
      ...this._drawParts(),
      this._drawFindings(),
      ...this._drawChannels(),
      this._drawNote(),
    ];
  }

  _nameOf(id) {
    const device = this._hass.devices?.[id];
    return device?.name_by_user || device?.name || "Grandstream";
  }

  /** Names in a sentence. Each keeps its own direction of writing. */
  _names(ids) {
    return ids.map((id) => `\u2068${this._nameOf(id)}\u2069`).join(", ");
  }

  _drawLevel(score, name, ...children) {
    const level = levelOf(score);
    return html("div", { class: `${name} level ${level}` }, icon(LEVELS[level]), html("span", {}, children));
  }

  /** What opens and closes a box below it. The focus stays here, so Escape must work here too. */
  _opener(key, attributes = {}) {
    return {
      type: "button",
      "aria-expanded": String(this._open === key),
      "data-focus": key,
      onclick: () => this._show(this._open === key ? undefined : key),
      onkeydown: (event) => event.key === "Escape" && this._open === key && this._show(undefined),
      ...attributes,
    };
  }

  _show(key) {
    this._open = key;
    this._time = undefined;
    this._render();
  }

  _closer(key) {
    return () => {
      this._focusNext = key;
      this._show(undefined);
    };
  }

  _drawClosable(key, ...content) {
    const close = this._closer(key);
    return this._drawBox(content.flat(), close, [["close", close]]);
  }

  // --- Score ---

  _drawHeader(title) {
    const { score, devices, findings, history, learning_days: days } = this._state;
    const learning = devices.map((device) => device.learning);
    this._isLearning = learning.every((day) => day != null);
    let headline;
    if (score != null) headline = this._drawLevel(score, "headline", `${score} `, this._text(levelOf(score)));
    else {
      const text = this._isLearning ? this._text("learning", { day: Math.max(...learning), days }) : this._text("scoreUnknown");
      headline = html("div", { class: "headline idle" }, text);
    }
    const count = findings.length;
    const problems = count === 1 ? this._text("problemsOne") : count > 1 && this._text("problems", { count });
    const status = problems || (this._isLearning && this._text("learningHelp"));
    const hasWeek = history?.length > 0;
    const parts = [
      title,
      headline,
      (status || hasWeek) &&
        html(
          "div",
          { class: "bottom-row" },
          html("div", { class: "status" }, status),
          hasWeek && html("div", { class: "week" }, this._text("week"), icon(CHEVRON, "chevron")),
        ),
    ];
    return hasWeek
      ? html("button", this._opener("week", { class: "header" }), parts)
      : html("div", { class: "header" }, parts);
  }

  _drawWarnings() {
    const silent = this._state.devices.filter((device) => !device.online).map((device) => device.device_id);
    if (!silent.length) return null;
    return html(
      "div",
      { class: "warning" },
      icon(WARNING),
      html("span", {}, this._text("noAnswer", { names: this._names(silent) })),
    );
  }

  _drawParts() {
    const parts = Object.entries(this._state.parts);
    if (!parts.length) return [];
    const [name, part] = parts.find(([key]) => this._open === `part ${key}`) ?? [];
    return [
      html(
        "div",
        { class: "parts" },
        parts.map(([key, { score }]) =>
          html(
            "button",
            this._opener(`part ${key}`, { class: "part" }),
            html("div", { class: "name" }, this._text(key), key === "internet" && this._state.latency === false && " *"),
            html("div", { class: "score" }, score),
            this._drawLevel(score, "", this._text(levelOf(score))),
          ),
        ),
      ),
      part &&
        this._drawClosable(
          `part ${name}`,
          html("div", { class: "title" }, this._text(name)),
          html("ul", { class: "rows" }, part.checks.map((check) => this._drawCheck(check))),
        ),
    ];
  }

  _drawCheck({ check, score, device_id: id }) {
    return html(
      "li",
      { class: "row" },
      html(
        "div",
        {},
        this._text(check),
        score < 100 &&
          html("div", { class: "soft" }, this._text("worstAt", { device: this._names([id]) })),
      ),
      this._drawLevel(score, "", `${score} `, this._text(levelOf(score))),
    );
  }

  // --- The last week ---

  _drawWeek() {
    const history = this._state.history ?? [];
    if (!history.length) return this._drawClosable("week", this._text("weekEmpty"));
    const end = Math.max(Date.now() / 1000, history.at(-1)[0] + HOUR);
    const start = end - WEEK;
    const points = history
      .map(([time, score]) => ({ time, score, x: (100 * (time + HOUR / 2 - start)) / WEEK }))
      .filter((point) => point.x >= 0);
    if (!points.length) return this._drawClosable("week", this._text("weekEmpty"));

    // A missing hour leaves a gap: nobody knows what happened then.
    const line = points
      .map(({ time, score, x }, i) => {
        const place = `${x.toFixed(3)} ${100 - score}`;
        const isNext = i > 0 && time - points[i - 1].time <= HOUR;
        return isNext ? `L${place}` : `M${place}h.001`; // also shows an hour that stands alone
      })
      .join("");
    const low = points.reduce((lowest, point) => (point.score < lowest.score ? point : lowest));
    const average = Math.round(points.reduce((sum, point) => sum + point.score, 0) / points.length);
    const facts = this._text("weekFacts", { average, lowest: low.score, time: this._formatTime(low.time) });

    const marker = html("div");
    const plot = html(
      "div",
      {
        class: "plot",
        role: "slider",
        tabindex: "0",
        "aria-label": this._text("week"),
        "aria-valuemin": "0",
        "aria-valuemax": "100",
        "data-focus": "plot",
        onpointerdown: (event) => point(event),
        onpointermove: (event) => point(event),
        onpointerleave: () => mark(undefined),
        onblur: () => mark(undefined),
        onkeydown: (event) => {
          const steps = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, Home: -Infinity, End: Infinity };
          const step = steps[event.key];
          if (!step) return;
          event.preventDefault();
          const now = points.findIndex((item) => item.time === this._time);
          const from = now < 0 ? points.length - 1 : now;
          mark(points[Math.max(0, Math.min(points.length - 1, now < 0 && step === -1 ? from : from + step))]);
        },
      },
      svg(
        "svg",
        { viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" },
        svg("path", { class: "grid", d: "M0 0H100M0 50H100M0 100H100" }),
        svg("path", { class: "line", d: line }),
      ),
      marker,
    );
    const point = (event) => {
      const box = plot.getBoundingClientRect();
      const x = (100 * (event.clientX - box.left)) / box.width;
      mark(points.reduce((best, item) => (Math.abs(item.x - x) < Math.abs(best.x - x) ? item : best)));
    };
    const mark = (chosen) => {
      this._time = chosen?.time; // a redraw keeps it
      const { time, score } = chosen ?? points.at(-1);
      plot.setAttribute("aria-valuenow", score);
      plot.setAttribute("aria-valuetext", `${this._formatTime(time)}: ${score} ${this._text(levelOf(score))}`);
      if (!chosen) {
        marker.replaceChildren();
        return;
      }
      const left = `left: ${chosen.x}%;`;
      marker.replaceChildren(
        html("div", { class: "cross", style: left }),
        html("div", { class: "dot", style: `${left} top: ${100 - score}%` }),
        html(
          "div",
          { class: "tip", dir: "auto", style: `${left} transform: translateX(-${chosen.x}%)` },
          this._drawLevel(score, "", `${score} `, this._text(levelOf(score))),
          this._formatTime(time),
        ),
      );
    };
    mark(points.find((item) => item.time === this._time));

    return this._drawClosable(
      "week",
      html("div", { class: "title" }, this._text("week")),
      html(
        "div",
        { class: "chart" },
        html("div", { class: "scale", "aria-hidden": "true" }, [100, 50, 0].map((value) => html("span", {}, value))),
        plot,
        html("div", { class: "days", "aria-hidden": "true" }, this._drawDays(start, end)),
      ),
      html("div", { class: "soft" }, facts),
    );
  }

  /** The names of the days, each in the middle of its day. Days that are mostly cut off get none. */
  _drawDays(start, end) {
    const format = this._dateFormat({ weekday: "short" });
    const days = [];
    for (let time = Math.ceil(start / HOUR) * HOUR; time < end; time += HOUR) {
      const name = format.format(time * 1000);
      if (days.at(-1)?.name === name) days.at(-1).hours++;
      else days.push({ name, time, hours: 1 });
    }
    return days
      .filter(({ hours }) => hours >= 16)
      .map(({ name, time, hours }) => {
        const middle = (100 * (time + (hours * HOUR) / 2 - start)) / WEEK;
        return html("span", { style: `left: ${middle}%` }, name);
      });
  }

  _dateFormat(options) {
    const { time_zone: zone, time_format: clock } = this._hass.locale ?? {};
    return new Intl.DateTimeFormat(this._language, {
      timeZone: zone === "server" ? this._hass.config?.time_zone : undefined,
      hour12: { 12: true, 24: false }[clock],
      ...options,
    });
  }

  _formatTime(time) {
    return this._dateFormat({ weekday: "long", hour: "numeric", minute: "2-digit" }).format(time * 1000);
  }

  // --- Problems ---

  _drawFindings() {
    const { findings, parts, score, devices } = this._state;
    if (!findings.length) {
      const scores = [score, ...Object.values(parts).map((part) => part.score)].filter((value) => value != null);
      if (scores.some((value) => value < 80)) return html("div", { class: "fine" }, this._text("noneFound"));
      if (devices.some((device) => !device.online)) return null;
      return scores.length
        ? this._drawLevel(100, "fine", this._text("allFine"))
        : html("div", { class: "fine" }, this._text("noneYet"));
    }
    this._loadTexts();
    const shown = findings.filter(({ id }, i) => this._all || i < SHOWN || this._open === `finding ${id}`);
    const toggle = () => {
      this._all = !this._all;
      this._render();
    };
    return html(
      "div",
      { class: "findings" },
      shown.flatMap((finding) => this._drawFinding(finding)),
      findings.length > SHOWN &&
        (this._all || shown.length < findings.length) &&
        html(
          "button",
          { type: "button", class: "more", "data-focus": "more", "aria-expanded": String(Boolean(this._all)), onclick: toggle },
          this._all ? this._text("less") : this._text("more", { count: findings.length - shown.length }),
        ),
    );
  }

  /** A problem, with what, why and what to do if it was opened. The texts are the ones of the repairs. */
  _drawFinding({ id, severity, text, evidence, device_id: device, port, other }) {
    const key = `finding ${id}`;
    const isolate = (name) => `\u2068${name ?? ""}\u2069`;
    const values = {
      device: this._names([device]),
      port: isolate(port),
      other_device: other ? this._names([other.device_id]) : "",
      other_port: isolate(other?.port),
      ...Object.fromEntries(Object.entries(evidence).map(([name, value]) => [name, String(value)])),
    };
    const say = (part) => this._hass.localize?.(`component.grandstream.issues.${text}.${part}`, values);
    const place = [values.device, port && values.port].filter(Boolean).join(", ");
    const title = say("title") || this._text("problemAt", { place });
    const level = severity === "critical" ? "poor" : "fair";
    return [
      html(
        "button",
        this._opener(key, { class: "finding" }),
        icon(LEVELS[level], level),
        html("span", {}, title),
        icon(CHEVRON, "chevron"),
      ),
      this._open === key && this._drawClosable(key, drawMarkdown(say("description") || title)),
    ];
  }

  /** Home Assistant only loads the texts of repairs when it needs them. Once they are there, hass.localize changes. */
  async _loadTexts() {
    const language = this._language;
    if (this._loading === language) return;
    this._loading = language;
    try {
      await this._hass.loadBackendTranslation("issues", "grandstream");
    } catch {
      if (this._loading === language) this._loading = undefined; // tried again with the next drawing
    }
  }

  // --- Wi-Fi channels ---

  /** Which access points use the same or a neighbouring channel. Only information: they may not hear each other. */
  _drawChannels() {
    const bands = new Map();
    for (const { device_id: id, channels } of this._state.devices) {
      for (const { radio, channel } of channels) bands.set(radio, [...(bands.get(radio) ?? []), { id, channel }]);
    }
    if (!bands.size) return [];
    const lists = [...bands].sort(([a], [b]) => a.localeCompare(b)).map(([radio, users]) => ({
      radio,
      users: users.map((user) => ({
        ...user,
        others: users.filter((other) => other !== user && overlaps(radio, user.channel, other.channel)),
      })),
    }));
    const isShared = lists.some(({ users }) => users.length > 1);
    const overlap = lists.some(({ users }) => users.some(({ others }) => others.length));
    return [
      html(
        "button",
        this._opener("channels", { class: "action" }),
        icon(ICONS["access-point"]),
        this._text("channels"),
        html("span", { class: "side-text" }, isShared && this._text(overlap ? "overlap" : "noOverlap")),
        icon(CHEVRON, "chevron"),
      ),
      this._open === "channels" &&
        this._drawClosable(
          "channels",
          lists.map(({ radio, users }) => this._drawBand(radio, users)),
          isShared &&
            html(
              "div",
              { class: "soft" },
              [
                overlap && "overlapHelp",
                bands.get("1")?.length > 1 && "overlapChannels",
                bands.get("2")?.length > 1 && "overlapWidth",
              ]
                .filter(Boolean)
                .map((key) => this._text(key))
                .join(" "),
            ),
        ),
    ];
  }

  _drawBand(radio, users) {
    return html(
      "div",
      {},
      html("div", { class: "heading" }, html("bdi", {}, BANDS[radio] ?? this._text("radio", { radio }))),
      html(
        "ul",
        { class: "rows" },
        users.map(({ id, channel, others }) =>
          html(
            "li",
            { class: "row" },
            html(
              "div",
              {},
              separate([this._nameOf(id)]),
              others.length > 0 &&
                html(
                  "div",
                  { class: "soft" },
                  this._text("overlapsWith", { names: this._names(others.map((other) => other.id)) }),
                ),
            ),
            html("span", { class: "channel" }, this._text("channel", { channel })),
          ),
        ),
      ),
    );
  }

  _drawNote() {
    const learning = this._isLearning ? [] : this._state.devices.filter((device) => device.learning != null);
    const lines = [
      learning.length === 1 && this._text("learningOne", { names: this._names([learning[0].device_id]) }),
      learning.length > 1 && this._text("learningSome", { count: learning.length }),
      this._state.parts.internet && this._state.latency === false && this._text("latencyMissing"),
    ].filter(Boolean);
    return lines.length > 0 && html("div", { class: "note" }, lines.map((line) => html("p", {}, line)));
  }
}

interfaceReady.then(() => customElements.get(TYPE) ?? customElements.define(TYPE, GrandstreamHealthCard));
window.customCards = window.customCards || [];
window.customCards.push({
  type: TYPE,
  get name() {
    return pageText("health");
  },
  get description() {
    return pageText("healthDescription");
  },
  preview: true,
  documentationURL: DOCUMENTATION,
});
