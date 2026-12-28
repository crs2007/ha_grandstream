// SPDX-FileCopyrightText: 2027 Sharon (crs2007)
// SPDX-License-Identifier: MIT
//
// Home Assistant draws the same icon for every device on an integration's page, and the icons
// of all entities in the same color. An integration cannot change either. This does, for
// Grandstream devices and entities only: icons by the kind of device, colors by the state.
// It relies on internals of the page: if they change, the standard look simply stays.

const ROW = "ha-config-entry-device-row";
const BADGE = "state-badge"; // draws the icon of an entity in a list

// Drawn for this integration, on the 24 x 24 grid of Material Design Icons.
const ROUTER =
  "M9 2L13 6H10V11H8V6H5ZM15 11L11 7H14V2H16V7H19ZM5 13H19A2 2 0 0 1 21 15V19A2 2 0 0 1 19 21H5A2 2 0 0 1 3 19V15A2 2 0 0 1 5 13ZM6 18H8V16H6ZM9.5 18H11.5V16H9.5ZM13 18H15V16H13Z";
const SWITCH =
  "M3 5H21A2 2 0 0 1 23 7V17A2 2 0 0 1 21 19H3A2 2 0 0 1 1 17V7A2 2 0 0 1 3 5ZM3 16.5H6V12.5H5.25V11.5H3.75V12.5H3ZM4 9H5V8H4ZM8 16.5H11V12.5H10.25V11.5H8.75V12.5H8ZM9 9H10V8H9ZM13 16.5H16V12.5H15.25V11.5H13.75V12.5H13ZM14 9H15V8H14ZM18 16.5H21V12.5H20.25V11.5H18.75V12.5H18ZM19 9H20V8H19Z";
const ACCESS_POINT =
  "M2 3H22V5C22 7.8 17.5 9 12 9S2 7.8 2 5ZM11 7H13V5H11ZM16.95 12.95A7 7 0 0 1 7.05 12.95L8.46 11.54A5 5 0 0 0 15.54 11.54ZM19.78 15.78A11 11 0 0 1 4.22 15.78L5.64 14.36A9 9 0 0 0 18.36 14.36Z";

// An SFP socket, in the style of mdi:ethernet. Home Assistant has no icon for it.
const SFP =
  "M4.38 3H19.63C20.94 3 22 4.06 22 5.38V19.63A2.37 2.37 0 0 1 19.63 22H4.38C3.06 22 2 20.94 2 19.63V5.38C2 4.06 3.06 3 4.38 3ZM4 7V16H10V18H14V16H20V7ZM7 10H17V13H7Z";

// Makes "grandstream:sfp" an icon that entities, dashboards and the icon picker can use.
window.customIcons = window.customIcons ?? {};
window.customIcons.grandstream = {
  getIcon: async (name) => (name === "sfp" ? { path: SFP } : undefined),
  getIconList: async () => [{ name: "sfp", keywords: ["port", "fiber", "network"] }],
};

const KINDS = [
  ["router", /^GWN70/i],
  ["switch", /^GWN7[78]/i],
  ["access-point", /^GWN76/i],
];

export const ICONS = { router: ROUTER, switch: SWITCH, "access-point": ACCESS_POINT };

export const isOurs = (device) => Boolean(device?.identifiers?.some(([domain]) => domain === "grandstream"));

export const kindOf = (device) =>
  isOurs(device) ? KINDS.find(([, model]) => model.test(device.model ?? ""))?.[0] : undefined;

/**
 * Wait for the user interface. While it starts, it replaces window.customElements, and what was
 * registered before is lost. This script can be faster, so look at the current registry each time.
 */
export const interfaceReady = new Promise((resolve) => {
  const check = () => (window.customElements.get("home-assistant") ? resolve() : setTimeout(check, 20));
  check();
});

const standardIcons = new WeakMap();

const setIcon = (row) => {
  const element = row.renderRoot?.querySelector('ha-svg-icon[slot="start"]');
  if (!element) return;
  const icon = ICONS[kindOf(row.device)];
  if (icon) {
    if (!standardIcons.has(element)) standardIcons.set(element, element.path);
    element.path = icon;
  } else if (standardIcons.has(element)) {
    // The page reused the row for another device.
    element.path = standardIcons.get(element);
    standardIcons.delete(element);
  }
};

const GREEN = "var(--green-color)";
const AMBER = "var(--amber-color)";
const GREY = "var(--grey-color)";
const RED = "var(--red-color)";

// By the translation key of the entity. An unused port is normal, so it is grey and not red.
const COLORS = {
  online: { on: () => GREEN, off: () => RED },
  port_enabled: { on: () => GREEN, off: () => GREY },
  // Without a known speed, a link is just a link.
  port_link: { on: ({ link_speed: speed }) => (speed && speed < 1000 ? AMBER : GREEN), off: () => GREY },
};

const colorFor = (state) => {
  const entity = document.querySelector("home-assistant")?.hass?.entities?.[state?.entity_id];
  const colors = entity?.platform === "grandstream" ? COLORS[entity.translation_key] : undefined;
  return colors?.[state.state]?.(state.attributes); // Home Assistant itself colors "unavailable"
};

const colored = new WeakSet();

const setColor = (badge) => {
  // Cards on a dashboard choose the color themselves.
  const chosen = badge.color !== undefined || badge.stateColor !== undefined;
  const color = chosen ? undefined : colorFor(badge.stateObj);
  if (color) {
    badge.style.setProperty("--state-icon-color", color);
    colored.add(badge);
  } else if (colored.delete(badge)) {
    // Now without a color, or reused for another entity.
    badge.style.removeProperty("--state-icon-color");
  }
};

/** Run a function whenever an element of the user interface has drawn itself. */
const afterUpdate = async (name, callback) => {
  await interfaceReady;
  await customElements.whenDefined(name);
  const element = customElements.get(name).prototype;
  const updated = element.updated;
  element.updated = function (...args) {
    updated?.apply(this, args);
    callback(this);
  };
};

afterUpdate(ROW, setIcon);
afterUpdate(BADGE, setColor);
