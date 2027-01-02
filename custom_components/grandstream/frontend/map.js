// SPDX-FileCopyrightText: 2027 Sharon (crs2007)
// SPDX-License-Identifier: MIT
//
// Dashboard card with a map of all Grandstream devices: which port leads to which device, and what else
// is plugged in. The integration finds the connections (topology.py); administrators can correct them.
// Described in docs/card-design.md.
//
// Names come from the devices: always add them as text, never as HTML.

import {
  DOCUMENTATION,
  DOWN,
  GIGABIT,
  GLOBE,
  LiveCard,
  UP,
  WARNING,
  drawDevice,
  formatDuration,
  formatSpeed,
  html,
  icon,
  inOrder,
  pageText,
  separate,
  shortName,
} from "./cards.js";
import { interfaceReady, kindOf } from "./device-icons.js";

const TYPE = "grandstream-map-card";
const COLUMN = 176; // width that a device needs next to others; with less, the map is an indented list
const CHOOSING_MS = 30000; // an open list of choices, or typing a name, stops the drawing, but not forever
const LEVELS = ["router", "switch", "access-point"];

const STYLES = `
  .map-title { font-size: 11px; line-height: 16px; letter-spacing: .1em; text-transform: uppercase; color: var(--faint); overflow-wrap: anywhere; }
  .tree, .tree ul { list-style: none; margin: 0; padding: 0; }
  .tree { --good-line: rgb(var(--light-link)); --slow-line: rgb(var(--light-poe)); }
  .branch { position: relative; min-width: 0; }
  .node {
    box-sizing: border-box; display: flex; flex-direction: column; gap: 6px; padding: 8px 10px;
    background: var(--panel); border: 1px solid var(--line); border-radius: 12px;
  }
  /* The picture above the texts, or next to them if there is room. */
  .device { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; min-width: 0; border-radius: 6px; }
  .texts { flex: 1 1 150px; min-width: 0; }
  .texts .where b { color: var(--text); }
  .texts .headline { font-size: 18px; line-height: 23px; }
  .node.silent { border-style: dashed; }
  .node.silent .picture { filter: grayscale(1) opacity(.4); }

  .cable { display: flex; align-items: center; gap: 6px; border-radius: 8px; font-size: 11px; line-height: 14px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .cable:hover, .plug:hover { background: var(--line); }
  .cable[aria-expanded="true"], .plug[aria-expanded="true"] { background: var(--line); box-shadow: inset 0 0 0 1px var(--action); }
  .wire { --wire: var(--faint); flex: none; border: 0 dashed var(--wire); }
  .live .wire { --wire: var(--good-line); border-style: solid; }
  .live.slow .wire { --wire: var(--slow-line); }
  .cable .speed { order: 0; width: auto; font-size: 10px; }
  .remark { display: flex; align-items: center; gap: 4px; }
  .cable .guess { color: var(--action); font-size: 13px; }
  .cable svg, .plug svg { flex: none; width: 14px; height: 14px; color: var(--faint); }
  .cable svg.alert, .plug svg.alert { color: var(--warn); }

  .plugs { display: flex; flex-wrap: wrap; gap: 4px; }
  .plug {
    display: flex; align-items: center; gap: 5px; box-sizing: border-box; min-height: 26px; max-width: 100%; padding: 3px 8px;
    border: 1px solid var(--line); border-radius: 8px; font-size: 11px; line-height: 14px;
  }
  .plug .lamp-dot { flex: none; box-sizing: border-box; width: 7px; height: 7px; border-radius: 50%; border: 1px dashed var(--faint); }
  .plug.live .lamp-dot { border: 0; background: var(--good-line); }
  .plug.live.slow .lamp-dot { background: var(--slow-line); }
  .plug b { flex: none; font-variant-numeric: tabular-nums; }
  .plug .what { min-width: 0; overflow-wrap: anywhere; }
  .plug.unknown .what { color: var(--faint); }
  .plug .speed { order: 0; flex: none; width: auto; }

  /* Narrow: an indented list, with a line along the side of what is on the next level. */
  .list ul ul { margin-inline-start: 12px; }
  .list .cable { min-height: 34px; padding-inline: 8px; }
  .list .wire { width: 18px; border-top-width: 3px; }
  .list ul ul > .branch::before { content: ""; position: absolute; inset-block: 0; inset-inline-start: 0; border-inline-start: 3px solid var(--faint); }
  .list ul ul > .branch:last-child::before { bottom: auto; height: 34px; }
  .list ul ul > .branch > .node { margin-inline-start: 8px; }

  /* Wide: levels from top to bottom. */
  .wide .tree, .wide ul { display: flex; justify-content: center; }
  .wide .tree { flex-wrap: wrap; gap: 16px 0; }
  .wide .branch { flex: var(--leaves) 1 0; display: flex; flex-direction: column; align-items: center; padding-inline: 4px; }
  .wide .tree > .branch { flex: 1 1 auto; }
  .wide .branch > ul { align-self: stretch; margin-inline: -4px; }
  .wide .node { width: 100%; max-width: 340px; }
  .wide .has-children > .node::after { content: ""; align-self: center; height: 10px; margin-bottom: -19px; border-inline-start: 3px solid var(--faint); }
  .wide .has-children > ul { margin-top: 10px; }
  .wide ul ul > .branch::before { content: ""; position: absolute; top: 0; inset-inline: 0; border-top: 3px solid var(--faint); }
  .wide ul ul > .branch:first-child::before { inset-inline-start: calc(50% - 1.5px); }
  .wide ul ul > .branch:last-child::before { inset-inline-end: calc(50% - 1.5px); }
  /* The line runs from device to device, with the port numbers at its ends. */
  .wide .cable { display: grid; grid-template: "note wire ." 5px "note wire from" 14px "note wire ." 13px "note wire to" 14px / 1fr auto 1fr; gap: 0 5px; min-width: 60px; padding: 0 4px; }
  .wide .cable:has(> svg) { grid-template: ". top ." 16px "note wire ." 22px "note wire to" 14px / 1fr auto 1fr; }
  .wide .cable > svg { grid-area: top; justify-self: center; margin-inline: -7px; }
  .wide .wire { grid-area: wire; align-self: stretch; border-inline-start-width: 3px; }
  .wide .from { grid-area: from; justify-self: start; }
  .wide .to { grid-area: to; justify-self: start; }
  .wide .remark { grid-area: note; justify-self: end; }

  .unplaced { display: flex; flex-direction: column; gap: 8px; padding-top: 10px; border-top: 1px solid var(--line); }
  .unplaced .state { font-size: 12px; line-height: 17px; color: var(--soft); }
  .unplaced .heading { font-size: 13px; line-height: 18px; font-weight: 700; }
  .list .unplaced .tree > .branch + .branch, .list > .tree > .branch + .branch { margin-top: 8px; }
  .choice { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; }
  .choice select, .choice input {
    flex: 1 1 160px; min-width: 0; min-height: 36px; box-sizing: border-box; padding: 0 8px; font: inherit;
    color: var(--text); background: var(--card); border: 1px solid var(--faint); border-radius: 8px;
  }
  .box .problem { font-weight: 700; color: var(--warn); }
`;

const placeOf = (deviceId, port) => `${deviceId} ${port}`; // a device ID has no spaces

/** Return the ends of a cable as one: what is known from the ends that answer. */
const joinEnds = (one, other) => {
  const known = [one, other].filter((end) => end.device.online);
  const links = known.map((end) => end.port.link);
  const live = links.includes(true) && !links.includes(false);
  const speed = live ? known.map((end) => end.port.speed).find(Boolean) : null;
  return { live, speed, slow: Boolean(speed) && speed < GIGABIT };
};

/** Arrange the devices as trees along their links. A link that would close a circle is left out. */
const growTrees = (devices, links) => {
  const visited = new Set();
  const used = new Set();
  const grow = (device, uplink) => {
    visited.add(device.id);
    return { device, uplink, children: [] };
  };
  // Level by level, so that a device is as close to the router as possible.
  const growFrom = (device) => {
    const root = grow(device, null);
    for (let level = [root]; level.length; ) {
      const next = [];
      for (const node of level) {
        for (const port of node.device.ports) {
          const link = links.get(placeOf(node.device.id, port.key));
          if (!link || used.has(link.id) || visited.has(link.device.id)) continue;
          used.add(link.id);
          const child = grow(link.device, { from: { device: node.device, port }, to: link });
          node.children.push(child);
          next.push(child);
        }
      }
      level = next;
    }
    return root;
  };
  const sizeOf = (node) => node.children.reduce((sum, child) => sum + sizeOf(child), 1);
  const rank = (device) => (LEVELS.indexOf(device.kind) + LEVELS.length + 1) % (LEVELS.length + 1);
  const linked = (device) => device.ports.filter((port) => links.has(placeOf(device.id, port.key))).length;
  const order = [...devices].sort((a, b) => rank(a) - rank(b) || linked(b) - linked(a));

  const trees = [];
  for (const device of order) if (!visited.has(device.id)) trees.push(growFrom(device));
  let placed = trees.filter((tree) => tree.device.kind === "router" || tree.device.ports.some((port) => port.internet));
  if (!placed.length && trees.length) {
    const largest = trees.reduce((best, tree) => (sizeOf(tree) > sizeOf(best) ? tree : best));
    if (sizeOf(largest) > 1 || trees.length === 1) placed = [largest];
  }
  return { placed, unplaced: trees.filter((tree) => !placed.includes(tree)), used };
};

const countLeaves = (node) => node.children.reduce((sum, child) => sum + countLeaves(child), 0) || 1;

class GrandstreamMapCard extends LiveCard {
  static getStubConfig() {
    return {};
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        { name: "hide_unnamed", default: false, selector: { boolean: {} } },
      ],
      computeLabel: (field) => pageText(field.name),
      computeHelper: (field) => (field.name === "hide_unnamed" ? pageText("hideHelp") : undefined),
    };
  }

  constructor() {
    super(STYLES);
    this._watcher = new ResizeObserver(() => this._arrange());
  }

  setConfig(config) {
    if (config.title != null && typeof config.title !== "string") throw new Error("title must be a text");
    this._config = config;
    this._follow();
    this._render();
  }

  connectedCallback() {
    super.connectedCallback();
    this._watcher.observe(this._content);
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._watcher.disconnect();
    this._stopChoosing();
  }

  getCardSize() {
    return 9;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _command() {
    return { type: "grandstream/subscribe_map" };
  }

  _isChanged(before, hass) {
    return !before || (this._state?.devices ?? []).some(({ device_id: id }) => before.devices?.[id] !== hass.devices?.[id]);
  }

  /** Draw levels next to each other only if every device has room. */
  _arrange() {
    const wide = this._content.clientWidth >= (this._leaves ?? 1) * COLUMN;
    this._content.classList.toggle("wide", wide);
    this._content.classList.toggle("list", !wide);
  }

  _draw() {
    const title = html("div", { class: "map-title", dir: "auto" }, this._config.title || this._text("mapTitle"));
    if (!this._state) return [title, html("div", { class: "headline idle" }, this._text("loading"))];
    this._read();
    if (!this._devices.length) return [title, html("div", { class: "hint" }, this._text("mapEmpty"))];

    const { placed, unplaced, used } = growTrees(this._devices, this._links);
    this._used = used;
    this._leaves = Math.max(
      placed.reduce((sum, tree) => sum + countLeaves(tree), 0),
      ...unplaced.map(countLeaves),
    );
    this._arrange();
    const hasProblem = this._devices.some((device) => device.ports.some((port) => port.problem));
    const legend = [
      "legendMap",
      this._state.links.some((link) => link.likely) && "legendLikely",
      hasProblem && "legendProblem",
    ].filter(Boolean);
    const online = this._devices.filter((device) => device.online).length;
    const count = { count: online, total: this._devices.length };
    return [
      html(
        "div",
        {},
        title,
        html("div", { class: `headline ${online < count.total ? "warn" : ""}` }, this._text("devicesOnline", count)),
      ),
      placed.length > 0 && html("ul", { class: "tree" }, placed.map((tree) => this._drawBranch(tree))),
      unplaced.length > 0 && this._drawUnplaced(unplaced),
      this._drawDetails(),
      html("div", { class: "note" }, html("p", {}, legend.map((key) => this._text(key)).join(" "))),
    ];
  }

  /** Combine the state with the names and models that Home Assistant knows. */
  _read() {
    this._devices = this._state.devices.map((state) => {
      const device = this._hass.devices?.[state.device_id];
      return {
        id: state.device_id,
        name: device?.name_by_user || device?.name || "Grandstream",
        model: device?.model ?? "",
        kind: kindOf(device),
        online: state.online,
        clients: state.clients,
        started: state.started,
        host: state.host,
        ports: inOrder(state.ports).map((port) => ({
          ...port,
          short: shortName(port),
          problem: state.online && Boolean(port.problem),
        })),
      };
    });
    const devices = new Map(this._devices.map((device) => [device.id, device]));
    this._links = new Map(); // place of a port: the other end
    this._state.links.forEach(({ ends, manual, likely }, id) => {
      const [one, other] = ends.map((end) => {
        const device = devices.get(end.device_id);
        return { device, port: device?.ports.find((port) => port.key === end.port), id, manual, likely };
      });
      if (!one.port || !other.port) return;
      this._links.set(placeOf(one.device.id, one.port.key), other);
      this._links.set(placeOf(other.device.id, other.port.key), one);
    });
  }

  _drawBranch(node, showAll = false) {
    const { device, uplink, children } = node;
    const internet = !uplink && device.ports.find((port) => port.internet);
    return html(
      "li",
      { class: `branch ${children.length ? "has-children" : ""}`, style: `--leaves: ${countLeaves(node)}` },
      uplink && this._drawCable(uplink.from, uplink.to),
      internet && this._drawInternet(device, internet),
      this._drawNode(device, showAll),
      children.length > 0 && html("ul", {}, children.map((child) => this._drawBranch(child, showAll))),
    );
  }

  _drawCable(from, to) {
    const { live, speed, slow } = joinEnds(from, to);
    const problem = from.port.problem || to.port.problem;
    const facts = [
      ...[from, to].map(({ device, port }) => `${device.name} ${this._portName(port)}`),
      this._describe(live, speed),
      to.likely && this._text("likely"),
      problem && this._text("problem"),
    ].filter(Boolean);
    return this._drawButton(
      from,
      `cable ${live ? "live" : ""} ${slow ? "slow" : ""}`,
      facts.join(", "),
      html("span", { class: "from" }, from.port.short),
      html("span", { class: "wire" }),
      this._drawRemark(problem, slow && speed, to.likely),
      html("span", { class: "to" }, to.port.short),
    );
  }

  _drawInternet(device, port) {
    const live = device.online && Boolean(port.link);
    const slow = live && Boolean(port.speed) && port.speed < GIGABIT;
    const facts = [
      this._text("internet"),
      `${device.name} ${this._portName(port)}`,
      this._describe(live, port.speed),
      port.problem && this._text("problem"),
    ].filter(Boolean);
    return this._drawButton(
      { device, port },
      `cable ${live ? "live" : ""} ${slow ? "slow" : ""}`,
      facts.join(", "),
      icon(GLOBE),
      html("span", { class: "wire" }),
      this._drawRemark(port.problem, slow && port.speed),
      html("span", { class: "to" }, port.short),
    );
  }

  _drawRemark(problem, speed, likely) {
    if (!problem && !speed && !likely) return null;
    return html(
      "span",
      { class: "remark" },
      problem && icon(WARNING, "alert"),
      likely && html("span", { class: "guess" }, "?"),
      speed && html("span", { class: "speed" }, `${speed}M`),
    );
  }

  _drawButton({ device, port }, name, label, ...children) {
    const place = placeOf(device.id, port.key);
    const attributes = {
      type: "button",
      class: name,
      title: label,
      "aria-label": label,
      "aria-expanded": String(this._open === place),
      "data-focus": place,
      onclick: () => this._show(this._open === place ? undefined : place),
    };
    return html("button", attributes, children);
  }

  _drawNode(device, showAll) {
    const isLive = (port) => Boolean(port.link) && port.enabled !== false;
    const parts = [
      drawDevice(device.kind, device.online, device.ports, isLive),
      html(
        "span",
        { class: "texts" },
        html(
          "div",
          { class: "where" },
          separate([`Grandstream ${device.model}`.trim()]),
          " · ",
          html("b", { dir: "auto" }, device.name),
        ),
        html("div", { class: `headline ${device.online ? "" : "idle"}` }, this._summarize(device, isLive)),
        this._drawFacts({ host: device.host, started: device.online && device.started }),
      ),
    ];
    const plugs = device.ports.filter((port) => this._isPlugShown(device, port, showAll));
    return html(
      "div",
      { class: `node ${device.online ? "" : "silent"}` },
      this._hass.user?.is_admin
        ? html(
            "button",
            { type: "button", class: "device", "data-focus": device.id, onclick: () => this._openDevice(device.id) },
            parts,
          )
        : html("div", { class: "device" }, parts),
      plugs.length > 0 && html("div", { class: "plugs" }, plugs.map((port) => this._drawPlug(device, port))),
    );
  }

  /** What matters most: the clients of an access point, or the ports in use. */
  _summarize({ kind, online, clients, ports }, isLive) {
    if (!online) return this._text("offline");
    if (clients != null) return clients === 1 ? this._text("clientsOne") : this._text("clients", { count: clients });
    if (kind === "access-point" || !ports.length) return this._text("online");
    return this._text("connectedPorts", { count: ports.filter(isLive).length, total: ports.length });
  }

  /** The lines show the other ports. A port without link is left out, but a named one stays if its link is unknown. */
  _isPlugShown(device, port, showAll) {
    if (port.internet) return false;
    const link = this._links.get(placeOf(device.id, port.key));
    if (link) return !this._used.has(link.id);
    if (port.link === false) return false;
    return Boolean(port.label || (port.link && (showAll || !this._config.hide_unnamed)));
  }

  _drawPlug(device, port) {
    const link = this._links.get(placeOf(device.id, port.key));
    const live = device.online && Boolean(port.link);
    const slow = live && Boolean(port.speed) && port.speed < GIGABIT;
    const what = this._nameTarget(port, link);
    const facts = [
      `${device.name} ${this._portName(port)}`,
      what,
      this._describe(live, port.speed),
      port.problem && this._text("problem"),
    ].filter(Boolean);
    return this._drawButton(
      { device, port },
      `plug ${live ? "live" : ""} ${slow ? "slow" : ""} ${link || port.label ? "" : "unknown"}`,
      facts.join(", "),
      html("span", { class: "lamp-dot" }),
      html("b", {}, port.short),
      html("bdi", { class: "what" }, what),
      slow && html("span", { class: "speed" }, `${port.speed}M`),
      port.problem && icon(WARNING, "alert"),
    );
  }

  _nameTarget(port, link) {
    if (link) return `${link.device.name} ${this._portName(link.port)}`;
    if (port.internet) return this._text("internet");
    return port.label ?? this._text("unknownDevice");
  }

  /** The user may have named a port after what is plugged in, so this is what is printed on the device. */
  _portName(port) {
    return this._text("port", { port: port.number ?? port.key });
  }

  _describe(live, speed) {
    if (!live) return this._text("notConnected");
    return speed ? formatSpeed(this._language, speed) : this._text("connected");
  }

  _drawUnplaced(trees) {
    const wait = this._state.wait;
    const soon = wait != null && formatDuration(this._language, wait + 59);
    const help = [
      soon ? this._text("unplacedSoon", { time: soon }) : this._text("unplacedHelp"),
      this._hass.user?.is_admin && this._text("unplacedSet"),
    ];
    return html(
      "div",
      { class: "unplaced" },
      html(
        "div",
        {},
        html("div", { class: "heading" }, this._text("unplaced")),
        html("div", { class: "state" }, help.filter(Boolean).join(" ")),
      ),
      html("ul", { class: "tree" }, trees.map((tree) => this._drawBranch(tree, true))),
    );
  }

  // --- Details ---

  _show(place) {
    this._late = false; // it is drawn below
    this._stopChoosing();
    this._open = place;
    this._choice = this._name = this._problem = undefined;
    this._render();
    this._content.querySelector(".box")?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  _drawDetails() {
    const device = this._devices.find((item) => this._open?.startsWith(`${item.id} `));
    const port = device?.ports.find((item) => placeOf(device.id, item.key) === this._open);
    if (!port) return null;
    const place = this._open;
    const link = this._links.get(place);
    const cable = link ? joinEnds({ device, port }, link) : { live: device.online && port.link, speed: port.speed };
    // The traffic as seen from this port, also if only the other end answers.
    const swap = link && !device.online;
    const [rx, tx] = swap ? [link.port.tx, link.port.rx] : [port.rx, port.tx];
    const found = link?.likely ? "likely" : "found";
    const origin = link ? (link.manual ? "setByYou" : found) : port.manual && "setByYou";
    const known = device.online || link?.device.online;
    const facts = [
      known ? this._describe(cable.live, cable.speed) : this._text("offline"),
      origin && this._text(origin),
      (port.problem || link?.port.problem) && this._text("problem"),
    ];
    const close = () => {
      this._focusNext = place;
      this._show(undefined);
    };
    const isAdmin = this._hass.user?.is_admin && !port.internet;
    // The other end of a cable already says what is plugged in. But never take the field away while it is used.
    const isNamed = isAdmin && port.entity && (!link || this._name != null);
    const isolate = (...items) => items.map((item) => html("bdi", {}, item)).flatMap((item, i) => [i ? " · " : null, item]);
    return this._drawBox(
      [
        html(
          "div",
          {},
          html("div", { class: "title" }, isolate(device.name, this._portName(port))),
          html("div", { class: "title" }, "↔ ", html("bdi", {}, this._nameTarget(port, link))),
          html("div", { class: "state" }, facts.filter(Boolean).join(" · ")),
        ),
        cable.live &&
          html(
            "div",
            { class: "values" },
            this._drawRate(DOWN, port.internet ? "download" : "received", rx, true),
            this._drawRate(UP, port.internet ? "upload" : "sent", tx, true),
          ),
        isNamed && this._drawName(device, port, close),
        isAdmin && this._drawChoice(device, port, link),
        this._problem && html("div", { class: "problem", role: "alert" }, this._text("notSaved")),
      ],
      close,
      this._answers(device, port, close),
    );
  }

  _answers(device, port, close) {
    const edited = this._isRenamed(port) || this._isChosen(device, port);
    return edited ? [["cancel", close], ["save", () => this._save(device, port)]] : [["close", close]];
  }

  _isRenamed(port) {
    return this._name != null && this._name.trim() !== (port.label ?? "");
  }

  _isChosen(device, port) {
    const link = this._links.get(placeOf(device.id, port.key));
    return this._choice != null && this._choice !== this._currentChoice(port, link);
  }

  /** What is plugged in, in the user's words. This is the name of the link entity, so all cards show it. */
  _drawName(device, port, close) {
    const input = html("input", {
      type: "text",
      dir: "auto",
      autocomplete: "off",
      value: this._name ?? port.label ?? "",
      placeholder: this._text("nameExample"),
      "data-focus": "name",
      onfocus: () => this._startChoosing(),
      // Wait until the focus has moved on: drawing before that would lose it.
      onblur: () => setTimeout(() => this.shadowRoot.activeElement?.dataset.focus !== "name" && this._stopChoosing()),
      oninput: (event) => {
        this._name = event.target.value;
        this._startChoosing();
        // Only the answers: a new field in its place would disturb the keyboard of a phone.
        this._content.querySelector(".box .answers")?.replaceWith(this._drawAnswers(this._answers(device, port, close)));
      },
      onkeydown: (event) => {
        if (event.key === "Enter" && !event.isComposing && this._isRenamed(port)) this._save(device, port);
      },
    });
    return html("label", { class: "choice" }, this._text("name"), input);
  }

  _currentChoice(port, link) {
    if (!port.manual) return "automatic";
    return link ? placeOf(link.device.id, link.port.key) : "other";
  }

  _drawChoice(device, port, link) {
    const current = this._choice ?? this._currentChoice(port, link);
    const option = (value, ...text) => html("option", { value, selected: value === current }, ...text);
    const groups = this._devices
      .filter((other) => other !== device)
      .map((other) =>
        html(
          "optgroup",
          { label: other.name },
          other.ports
            .filter((item) => !item.internet)
            .map((item) => {
              // With the name of the device: a closed list shows only this text.
              const name = `${other.name} · ${this._portName(item)}`;
              return option(placeOf(other.id, item.key), item.label ? `${name} (${item.label})` : name);
            }),
        ),
      );
    const select = html(
      "select",
      {
        "data-focus": "choice",
        // A new list in its place would close the one that is open.
        onpointerdown: () => this._startChoosing(),
        onkeydown: (event) => event.key !== "Tab" && event.key !== "Escape" && this._startChoosing(),
        onblur: () => this._stopChoosing(),
        onchange: (event) => {
          this._choice = event.target.value;
          this._problem = undefined;
          this._late = true;
          this._stopChoosing();
        },
      },
      option("automatic", this._text("automatic")),
      groups,
      option("other", this._text("somethingElse")),
    );
    return html("label", { class: "choice" }, this._text("connectedTo"), select);
  }

  _startChoosing() {
    clearTimeout(this._choosing);
    this._choosing = setTimeout(() => this._stopChoosing(), CHOOSING_MS);
  }

  _stopChoosing() {
    clearTimeout(this._choosing);
    this._choosing = undefined;
    if (!this._late || this._pressed) return;
    this._late = false;
    this._render();
  }

  async _save(device, port) {
    const place = placeOf(device.id, port.key);
    const name = this._isRenamed(port) ? this._name.trim() : null;
    const choice = this._isChosen(device, port) ? this._choice : null;
    const send = (message) => this._hass.connection.sendMessagePromise(message);
    let problem;
    try {
      // An empty name brings back the original one.
      if (name != null) await send({ type: "config/entity_registry/update", entity_id: port.entity, name: name || null });
      if (choice != null) {
        const [id, ...key] = choice.split(" ");
        const target = key.length ? { device_id: id, port: key.join(" ") } : id;
        await send({ type: "grandstream/set_connection", device_id: device.id, port: port.key, connected_to: target });
      }
    } catch {
      problem = true;
    }
    if (this._open !== place) return; // another port was opened meanwhile
    this._problem = problem;
    if (!problem) {
      this._choice = this._name = undefined;
      this._focusNext = choice != null ? "choice" : "close";
    }
    this._late = false; // it is drawn below
    this._stopChoosing();
    this._render();
  }
}

interfaceReady.then(() => customElements.get(TYPE) ?? customElements.define(TYPE, GrandstreamMapCard));
window.customCards = window.customCards || [];
window.customCards.push({
  type: TYPE,
  get name() {
    return pageText("map");
  },
  get description() {
    return pageText("mapDescription");
  },
  preview: true,
  documentationURL: DOCUMENTATION,
});
