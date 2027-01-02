// SPDX-FileCopyrightText: 2027 Sharon (crs2007)
// SPDX-License-Identifier: MIT
//
// Dashboard cards for routers, switches and access points. All follow one template, described in
// docs/card-design.md: picture, name, status, panel with the ports, note and actions. The data comes
// from the integration itself (websocket.py), because most entities of a port are turned off by default.
// The network map (map.js) and the network health (health.js) use the same texts, colors and base class.
//
// Names come from the devices: always add them as text, never as HTML.

import { ICONS, interfaceReady, isOurs, kindOf } from "./device-icons.js";

const RETRY_MS = 5000; // after a restart, Home Assistant answers before the integration is ready
const HOLD_MS = 500;
const LABELED = 12; // more ports are drawn in two compact rows, without labels
export const GIGABIT = 1000;
export const DOCUMENTATION = "https://github.com/crs2007/ha_grandstream#dashboard-cards";

const TEXTS = {
  en: {
    router: "Grandstream router",
    switch: "Grandstream switch",
    "access-point": "Grandstream access point",
    description: "Its ports, their lights, speed and traffic.",
    connectedPorts: "{count} of {total} connected",
    online: "Online",
    offline: "Offline",
    powerOff: "Power off",
    powerOn: "Power on",
    loading: "Loading…",
    up: "up {time}",
    ports: "Ports",
    power: "Power",
    internet: "Internet",
    notConnected: "Not connected",
    noLink: "no link",
    off: "off",
    turnedOff: "Turned off",
    unknown: "Unknown",
    connected: "Connected",
    poe: "PoE",
    locked: "Locked",
    download: "Download",
    upload: "Upload",
    received: "Received",
    sent: "Sent",
    turnOn: "Turn on",
    turnOff: "Turn off",
    cancel: "Cancel",
    close: "Close",
    askOff: "Turn off {port}? Everything connected to it loses its connection.",
    askOn: "Turn on {port}?",
    askPowerOff: "Turn off the power of {device}?",
    askPowerOn: "Turn on the power of {device}?",
    webPage: "Web page",
    legendLink: "Green: connected, blinking with traffic. The speed is shown below 1 Gbit/s.",
    legendPoe: "Yellow: powers a device over the cable, as set in this card.",
    legendPoeReported: "Yellow: powers a device over the cable.",
    legendControl: "Tap a port to turn it off or on, hold it for details.",
    legendDetails: "Tap a port for details.",
    legendLocked: "Locked ports cannot be turned off here.",
    choose: "Choose a device in the settings of this card.",
    missing: "This device no longer exists. Choose another one in the settings of this card.",
    forbidden: "You do not have permission to see this device.",
    silent: "The device does not answer.",
    device_id: "Device",
    name: "Name",
    note: "Note",
    image: "Picture",
    url: "Address of the web page",
    legend: "Explain the lights",
    portSettings: "Ports",
    locked_ports: "Locked ports",
    important_ports: "Important ports",
    poe_ports: "Ports that power a device (PoE)",
    port_notes: "What stops when a port is off",
    powerSettings: "Power",
    power_switch: "Switch of the power outlet",
    power_tap_action: "Action instead of switching the outlet",
    power_sensor: "Power consumption",
    imageHelp: "For example /local/switch.png. Without one, the card draws the device.",
    nameHelp: "Without one, the card shows the area of the device.",
    portsHelp: "Numbers as shown on the card, such as 5.",
    importantHelp: "The card warns when one of these has no link.",
    notesHelp: "For example 2: Every Zigbee device stops.",
    map: "Grandstream network map",
    mapDescription: "Which port leads to which device, and what else is plugged in.",
    mapTitle: "Network map",
    mapEmpty: "There is no Grandstream device to show.",
    devicesOnline: "{count} of {total} online",
    clientsOne: "1 client",
    clients: "{count} clients",
    unknownDevice: "Unknown device",
    unplaced: "Connection not known yet",
    unplacedHelp: "A connection shows up after some time with traffic.",
    unplacedSoon: "The first connections show up in about {time}.",
    unplacedSet: "You can also tap a port and set it.",
    legendMap: "Green: 1 Gbit/s or more. Yellow: slower. Dashed: no link. Tap a line or port for details.",
    port: "Port {port}",
    found: "Found by comparing traffic",
    likely: "Likely, still being checked",
    legendLikely: "?: likely, still being checked.",
    setByYou: "Set by you",
    connectedTo: "Connected to",
    automatic: "Automatic",
    somethingElse: "Something else",
    nameExample: "For example Printer",
    save: "Save",
    notSaved: "This could not be saved.",
    title: "Title",
    hide_unnamed: "Hide unknown devices",
    hideHelp: "Shows only Grandstream devices and ports that you gave a name.",
    problem: "Problem found",
    legendProblem: "Triangle: a problem was found, see the network health card.",
    health: "Grandstream network health",
    healthDescription: "How well the network works, what is wrong and what to do about it.",
    healthTitle: "Network health",
    good: "Good",
    fair: "Fair",
    poor: "Poor",
    learning: "Learning (day {day} of {days})",
    learningHelp: "The score starts once it is known what is normal in this network.",
    learningOne: "{names} is still learning what is normal and does not count yet.",
    learningSome: "{count} devices are still learning what is normal and do not count yet.",
    scoreUnknown: "No score",
    problemsOne: "1 problem",
    problems: "{count} problems",
    week: "Last 7 days",
    weekFacts: "Average {average}. Lowest {lowest}, {time}.",
    weekEmpty: "There is no score of the last 7 days yet.",
    noAnswer: "No answer from {names}",
    allFine: "Everything looks fine",
    noneYet: "No problem found so far",
    noneFound: "No specific problem found. Tap a part with a low score to see why.",
    problemAt: "Problem on {place}",
    more: "{count} more",
    less: "Show less",
    reliability: "Reliability",
    wifi: "Wi-Fi",
    worstAt: "lowest: {device}",
    port_errors: "Broken packets",
    link_changes: "Lost links",
    restarts: "Restarts",
    device_links: "Cables between devices",
    load: "Processor and memory",
    internet_link: "Connection",
    latency: "Latency",
    internet_port: "Internet port",
    packet_loss: "Packet loss",
    client_signal: "Signal of the clients",
    channel_changes: "Channel changes",
    latencyMissing: "* Without latency. To include it, choose a latency sensor in the options of the router.",
    channels: "Wi-Fi channels",
    channel: "channel {channel}",
    radio: "Radio {radio}",
    overlap: "Overlap",
    noOverlap: "No overlap",
    overlapsWith: "overlaps with {names}",
    overlapHelp: "Access points that overlap slow each other down if they hear each other. This does not change the score.",
    overlapChannels: "At 2.4 GHz, only channels that are at least 5 apart don't overlap, such as 1, 6 and 11.",
    overlapWidth: "At 5 GHz, only the same channel is compared, because the devices don't report the channel width.",
  },
  he: {
    router: "נתב Grandstream",
    switch: "מתג Grandstream",
    "access-point": "נקודת גישה Grandstream",
    description: "הפורטים, הנורות, המהירות והתעבורה.",
    connectedPorts: "{count} מתוך {total} מחוברים",
    online: "פועל",
    offline: "לא זמין",
    powerOff: "החשמל כבוי",
    powerOn: "החשמל דולק",
    loading: "בטעינה…",
    up: "פועל {time}",
    ports: "פורטים",
    power: "חשמל",
    internet: "אינטרנט",
    notConnected: "לא מחובר",
    noLink: "אין חיבור",
    off: "כבוי",
    turnedOff: "כבוי",
    unknown: "לא ידוע",
    connected: "מחובר",
    poe: "PoE",
    locked: "נעול",
    download: "הורדה",
    upload: "העלאה",
    received: "נכנס",
    sent: "יוצא",
    turnOn: "הפעלה",
    turnOff: "כיבוי",
    cancel: "ביטול",
    close: "סגירה",
    askOff: "לכבות את {port}? כל מה שמחובר אליו יתנתק.",
    askOn: "להפעיל את {port}?",
    askPowerOff: "לכבות את החשמל של {device}?",
    askPowerOn: "להדליק את החשמל של {device}?",
    webPage: "דף הניהול",
    legendLink: "ירוק: מחובר, מהבהב כשיש תעבורה. המהירות מוצגת מתחת ל־\u20661 Gbit/s\u2069.",
    legendPoe: "צהוב: מזין התקן בחשמל דרך הכבל, לפי הגדרות הכרטיס.",
    legendPoeReported: "צהוב: מזין התקן בחשמל דרך הכבל.",
    legendControl: "לחיצה על פורט מכבה או מפעילה אותו, לחיצה ארוכה מציגה פרטים.",
    legendDetails: "לחיצה על פורט מציגה פרטים.",
    legendLocked: "פורטים נעולים אי אפשר לכבות מכאן.",
    choose: "יש לבחור התקן בהגדרות הכרטיס.",
    missing: "ההתקן כבר לא קיים. יש לבחור התקן אחר בהגדרות הכרטיס.",
    forbidden: "אין לך הרשאה לראות את ההתקן הזה.",
    silent: "ההתקן לא עונה.",
    device_id: "התקן",
    name: "שם",
    note: "הערה",
    image: "תמונה",
    url: "כתובת דף הניהול",
    legend: "הסבר על הנורות",
    portSettings: "פורטים",
    locked_ports: "פורטים נעולים",
    important_ports: "פורטים חשובים",
    poe_ports: "פורטים שמזינים התקן (PoE)",
    port_notes: "מה מפסיק לעבוד כשפורט כבוי",
    powerSettings: "חשמל",
    power_switch: "המתג של שקע החשמל",
    power_tap_action: "פעולה במקום מיתוג השקע",
    power_sensor: "צריכת חשמל",
    imageHelp: "לדוגמה ‎/local/switch.png. בלי תמונה הכרטיס מצייר את ההתקן.",
    nameHelp: "בלי שם, הכרטיס מציג את האזור של ההתקן.",
    portsHelp: "מספרים כפי שמוצגים בכרטיס, לדוגמה 5.",
    importantHelp: "הכרטיס מזהיר כשאין חיבור באחד מהם.",
    notesHelp: "לדוגמה ‎2: כל התקני ה־Zigbee מפסיקים לעבוד.",
    map: "מפת הרשת של Grandstream",
    mapDescription: "איזה פורט מוביל לאיזה התקן, ומה עוד מחובר.",
    mapTitle: "מפת הרשת",
    mapEmpty: "אין התקן Grandstream להצגה.",
    devicesOnline: "{count} מתוך {total} פועלים",
    clientsOne: "לקוח אחד",
    clients: "{count} לקוחות",
    unknownDevice: "התקן לא מוכר",
    unplaced: "החיבור עדיין לא ידוע",
    unplacedHelp: "חיבור מופיע אחרי זמן מה עם תעבורה.",
    unplacedSoon: "החיבורים הראשונים יופיעו בעוד {time} בערך.",
    unplacedSet: "אפשר גם ללחוץ על פורט ולקבוע אותו.",
    legendMap: "ירוק: \u20661 Gbit/s\u2069 ומעלה. צהוב: איטי יותר. מקווקו: אין חיבור. לחיצה על קו או פורט מציגה פרטים.",
    port: "פורט {port}",
    found: "נמצא לפי השוואת תעבורה",
    likely: "סביר, עדיין בבדיקה",
    legendLikely: "?: סביר, עדיין בבדיקה.",
    setByYou: "נקבע על ידך",
    connectedTo: "מחובר אל",
    automatic: "אוטומטי",
    somethingElse: "משהו אחר",
    nameExample: "לדוגמה מדפסת",
    save: "שמירה",
    notSaved: "השמירה נכשלה.",
    title: "כותרת",
    hide_unnamed: "הסתרת התקנים לא מוכרים",
    hideHelp: "מציג רק התקני Grandstream ופורטים שנתת להם שם.",
    problem: "נמצאה בעיה",
    legendProblem: "משולש: נמצאה בעיה, הפרטים בכרטיס תקינות הרשת.",
    health: "תקינות הרשת של Grandstream",
    healthDescription: "כמה טוב הרשת עובדת, מה לא תקין ומה לעשות.",
    healthTitle: "תקינות הרשת",
    good: "טוב",
    fair: "בינוני",
    poor: "חלש",
    learning: "בלמידה (יום {day} מתוך {days})",
    learningHelp: "הציון יופיע כשיהיה ידוע מה רגיל ברשת הזו.",
    learningOne: "{names} עדיין בלמידה של מה שרגיל, ולא נכלל בציון בינתיים.",
    learningSome: "{count} התקנים עדיין בלמידה של מה שרגיל, ולא נכללים בציון בינתיים.",
    scoreUnknown: "אין ציון",
    problemsOne: "בעיה אחת",
    problems: "{count} בעיות",
    week: "7 הימים האחרונים",
    weekFacts: "ממוצע {average}. הנמוך ביותר {lowest}, {time}.",
    weekEmpty: "עדיין אין ציון מ־7 הימים האחרונים.",
    noAnswer: "אין מענה מ־{names}",
    allFine: "הכול נראה תקין",
    noneYet: "לא נמצאה בעיה עד עכשיו",
    noneFound: "לא נמצאה בעיה מסוימת. לחיצה על חלק עם ציון נמוך מציגה את הסיבה.",
    problemAt: "בעיה ב־{place}",
    more: "עוד {count}",
    less: "להציג פחות",
    reliability: "אמינות",
    wifi: "Wi-Fi",
    worstAt: "הנמוך ביותר: {device}",
    port_errors: "חבילות פגומות",
    link_changes: "ניתוקים בפורטים",
    restarts: "הפעלות מחדש",
    device_links: "כבלים בין התקנים",
    load: "מעבד וזיכרון",
    internet_link: "חיבור",
    latency: "זמן תגובה",
    internet_port: "פורט האינטרנט",
    packet_loss: "אובדן חבילות",
    client_signal: "האות של הלקוחות",
    channel_changes: "החלפות ערוץ",
    latencyMissing: "* ללא זמן תגובה. כדי לכלול אותו, יש לבחור חיישן זמן תגובה באפשרויות של הנתב.",
    channels: "ערוצי Wi-Fi",
    channel: "ערוץ {channel}",
    radio: "משדר {radio}",
    overlap: "יש חפיפה",
    noOverlap: "אין חפיפה",
    overlapsWith: "חופף עם {names}",
    overlapHelp: "נקודות גישה חופפות מאטות זו את זו אם הן קולטות זו את זו. זה לא משנה את הציון.",
    overlapChannels: "ב־\u20662.4 GHz\u2069, רק ערוצים במרחק 5 לפחות לא חופפים, לדוגמה 1, 6 ו־11.",
    overlapWidth: "ב־\u20665 GHz\u2069 נבדק רק אם הערוץ זהה, כי ההתקנים לא מדווחים על רוחב הערוץ.",
  },
};

/** Return the language of the texts: English if there are none in the chosen language. */
const textLanguage = (language) => {
  const base = language?.split("-")[0];
  return base in TEXTS ? base : "en";
};

export const translate = (language, key, values = {}) =>
  TEXTS[textLanguage(language)][key].replace(/\{(\w+)\}/g, (_, name) => values[name]);

// For the card picker and the editor, which do not tell the language.
export const pageText = (key) => translate(document.documentElement.lang, key);

const formatUnit = (language, value, unit, options) =>
  new Intl.NumberFormat(language, { style: "unit", unit, ...options }).format(value);

export const formatRate = (language, bits) => {
  if (bits == null) return "–";
  const [unit, size] =
    bits >= 1e9 ? ["gigabit", 1e9] : bits >= 1e6 ? ["megabit", 1e6] : ["kilobit", 1e3];
  const value = bits / size;
  // Hebrew mixes both directions in one unit ("Mb/שנ׳"), which is shown in the wrong order.
  const units = textLanguage(language) === "he" ? "en" : language;
  return formatUnit(units, value, `${unit}-per-second`, { maximumFractionDigits: value < 10 ? 1 : 0 });
};

export const formatSpeed = (language, megabits) => formatRate(language, megabits * 1e6);

/** Return "PoE", with the watts if the device tells them. */
const formatPoe = (language, watts) => {
  // Browsers know no unit for watts (formatUnit would fail).
  const power = watts && `${new Intl.NumberFormat(language, { maximumFractionDigits: 1 }).format(watts)}\u00a0W`;
  return [translate(language, "poe"), power].filter(Boolean).join(" ");
};

export const formatDuration = (language, seconds) => {
  const minutes = Math.max(1, Math.floor(seconds / 60));
  const parts = [
    [Math.floor(minutes / 1440), "day"],
    [Math.floor(minutes / 60) % 24, "hour"],
    [minutes % 60, "minute"],
  ];
  const options = { unitDisplay: textLanguage(language) === "en" ? "narrow" : "short" };
  return parts
    .filter(([value]) => value)
    .map(([value, unit]) => formatUnit(textLanguage(language), value, unit, options))
    .join(" ");
};

// --- Drawing ---------------------------------------------------------------------------------

const fill = (element, attributes, children) => {
  for (const [name, value] of Object.entries(attributes)) {
    if (value == null || value === false) continue;
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else element.setAttribute(name, value === true ? "" : value);
  }
  element.append(...children.flat().filter((child) => child != null && child !== false));
  return element;
};

export const html = (tag, attributes = {}, ...children) => fill(document.createElement(tag), attributes, children);

export const svg = (tag, attributes = {}, ...children) =>
  fill(document.createElementNS("http://www.w3.org/2000/svg", tag), attributes, children);

export const icon = (path, name) =>
  svg("svg", { viewBox: "0 0 24 24", class: name, "aria-hidden": "true" }, svg("path", { d: path }));

export const GLOBE =
  "M12 2A10 10 0 1 0 12 22A10 10 0 1 0 12 2ZM12 4C13 5 14 7.200 14.300 10H9.700C10 7.200 11 5 12 4ZM8.900 4.600C8.300 6.100 7.900 8 7.700 10H4.300A8 8 0 0 1 8.900 4.600ZM15.100 4.600A8 8 0 0 1 19.700 10H16.300C16.100 8 15.700 6.100 15.100 4.600ZM4.300 14H7.700C7.900 16 8.300 17.900 8.900 19.400A8 8 0 0 1 4.300 14ZM9.700 14H14.300C14 16.800 13 19 12 20C11 19 10 16.800 9.700 14ZM16.300 14H19.700A8 8 0 0 1 15.100 19.400C15.700 17.900 16.100 16 16.300 14Z";
export const DOWN = "M11 4H13V16L18.500 10.500L19.900 11.900L12 19.800L4.100 11.900L5.500 10.500L11 16Z";
export const UP = "M13 20H11V8L5.500 13.500L4.100 12.100L12 4.200L19.900 12.100L18.500 13.500L13 8Z";
const LOCK = "M7 10V7A5 5 0 0 1 17 7V10H18.500V21H5.500V10ZM9 10H15V7A3 3 0 0 0 9 7Z";
const PLUG = "M8 2H10V7H14V2H16V7H18V13L14.500 16.500V21H9.500V16.500L6 13V7H8Z";
export const WARNING = "M12 3L22 20H2ZM11 9V14H13V9ZM11 16V18H13V16Z";

/** Draw a router or switch from the side, with the lights of its ports. */
const drawBox = (ports, isLit) => {
  const rows = ports.length > LABELED ? 2 : 1;
  const columns = Math.ceil(ports.length / rows);
  const step = Math.min(8, 72 / Math.max(columns, 1));
  const jacks = ports.map((port, index) => {
    const x = 24 + Math.floor(index / rows) * step;
    const y = 17 + (x - 3) * 0.187 + (rows === 2 ? 2 + (index % 2) * 6 : 5);
    const height = rows === 2 ? 4 : 6;
    return svg(
      "g",
      { transform: `matrix(1 .187 0 1 ${x.toFixed(1)} ${y.toFixed(1)})` },
      svg("rect", { width: step * 0.82, height, class: "hole" }),
      isLit(port) && svg("rect", { width: step * 0.4, height: 1.3, class: "lit" }),
    );
  });
  return svg(
    "svg",
    { viewBox: "0 0 137 56", class: "picture", "aria-hidden": "true" },
    svg("path", { d: "M3 17L36 2L134 17L110 37Z", class: "top" }),
    svg("path", { d: "M3 17L110 37V54L3 31Z", class: "front" }),
    svg("path", { d: "M110 37L134 17V32L110 54Z", class: "side" }),
    svg("path", { d: "M115 38V44M119 35V41M123 32V38M127 28V34M130 26V31", class: "vents" }),
    svg("path", { d: "M3 17L110 37L134 17", class: "edge" }),
    jacks,
  );
};

const drawAccessPoint = (online) =>
  svg(
    "svg",
    { viewBox: "0 0 137 56", class: "picture", "aria-hidden": "true" },
    svg("path", { d: "M8 24A54 21 0 0 0 116 24V30A54 23 0 0 1 8 30Z", class: "rim" }),
    svg("ellipse", { cx: 62, cy: 24, rx: 54, ry: 21, class: "disc" }),
    svg("ellipse", { cx: 62, cy: 23, rx: 23, ry: 8.5, class: `ring ${online ? "on" : ""}` }),
  );

/** Draw a device with its lights as they are now. */
export const drawDevice = (kind, online, ports, isLive) =>
  kind === "access-point" ? drawAccessPoint(online) : drawBox(ports, (port) => online && isLive(port));

/** Put a dot between the items that are known. Each keeps its own direction of writing. */
export const separate = (items) => items.filter(Boolean).flatMap((item, i) => [i ? " · " : null, html("bdi", {}, item)]);

const STYLES = `
  :host { display: block; }
  ha-card {
    --card: #ffffff; --panel: #f3f5f7; --line: rgba(0, 0, 0, .1);
    --text: #24292f; --soft: #57606a; --faint: #656d76;
    --good: #047857; --warn: #c2410c; --slow: #854d0e; --action: #0969da; --danger: #b42318;
    --light-link: 22, 163, 74; --light-poe: 234, 179, 8; --light-off: #d0d7de;
    --socket: #24292f; --socket-edge: #8c959f; --latch: #57606a;
    height: 100%; box-sizing: border-box; overflow: hidden; padding: 14px;
    color: var(--text); background: var(--card); border: 0; border-radius: 24px;
    box-shadow: 0 12px 26px -16px rgba(0, 0, 0, .35);
  }
  ha-card.dark {
    --card: #161b22; --panel: #1c2128; --line: rgba(255, 255, 255, .08);
    --text: #c9d1d9; --soft: #8b949e; --faint: #7d8894;
    --good: #34d399; --warn: #fb923c; --slow: #facc15; --action: #58a6ff; --danger: #ff7b72;
    --light-link: 74, 222, 128; --light-poe: 250, 204, 21; --light-off: #2a3038;
    --socket: #0a0c0f; --socket-edge: #3a414b; --latch: #1f252c;
    box-shadow: 0 12px 26px -16px rgba(0, 0, 0, .9);
  }
  .content { display: flex; flex-direction: column; gap: 10px; }
  button { font: inherit; color: inherit; background: none; border: 0; margin: 0; padding: 0; text-align: start; }
  button, a { -webkit-tap-highlight-color: transparent; }
  button:not(:disabled) { cursor: pointer; }
  :focus-visible { outline: 2px solid var(--action); outline-offset: 2px; }
  svg { display: block; fill: currentColor; }

  .header { display: block; box-sizing: border-box; width: 100%; padding: 0 2px; border-radius: 10px; }
  .top-row { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 6px; }
  .picture { flex: none; width: 137px; height: 56px; object-fit: contain; object-position: left; margin-inline-start: -2px; }
  img.picture { width: auto; max-width: 180px; height: 64px; }
  .offline .picture { filter: grayscale(1) opacity(.4); }
  .top { fill: #8b9097; } .front { fill: #5d6269; } .side { fill: #474b51; }
  .edge { fill: none; stroke: #a9aeb5; stroke-width: .6; } .vents { fill: none; stroke: #2c2f34; stroke-width: 1.2; }
  .hole { fill: #0a0c0f; } .lit { fill: #4ade80; }
  .disc { fill: #e9ecef; stroke: #c3c8ce; stroke-width: .5; } .rim { fill: #b4bac1; }
  .ring { fill: none; stroke: #c3c8ce; stroke-width: 1.6; } .ring.on { stroke: #3b82f6; }
  .where { font-size: 11px; line-height: 16px; letter-spacing: .1em; text-transform: uppercase; color: var(--faint); overflow-wrap: anywhere; }
  .headline { font-size: 22px; line-height: 27px; font-weight: 800; color: var(--good); }
  .headline.warn { color: var(--warn); }
  .headline.idle { color: var(--faint); }
  .status { font-size: 12px; line-height: 18px; color: var(--soft); }
  .warning { display: flex; align-items: center; gap: 4px; font-size: 12px; line-height: 18px; font-weight: 700; color: var(--warn); }
  .warning svg { flex: none; width: 14px; height: 14px; }
  .stats { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: 4px; }
  .stat { display: flex; align-items: center; gap: 4px; font-size: 14px; line-height: 20px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .stat svg { width: 14px; height: 14px; color: var(--faint); }
  .watts { font-size: 22px; line-height: 26px; font-weight: 800; color: var(--slow); }
  .stat-label { font-size: 10px; line-height: 12px; letter-spacing: .07em; text-transform: uppercase; color: var(--faint); }

  /* The sockets of a device do not change places in languages written from right to left. */
  .panel {
    direction: ltr; display: flex; align-items: flex-start; gap: 6px; padding: 10px 6px 8px;
    background: var(--panel); border: 1px solid var(--line); border-radius: 12px;
  }
  .lamp { flex: none; width: 28px; display: flex; flex-direction: column; align-items: center; gap: 3px; font-size: 9px; line-height: 11px; color: var(--faint); }
  .area { flex: 1; min-width: 0; container-type: inline-size; }
  .ports { display: flex; flex-wrap: wrap; gap: 10px 6px; --width: min(76px, (100cqw - 6px) / 8); }
  .block { display: flex; }
  .port {
    position: relative; box-sizing: border-box; width: var(--width); padding: 2px 1px; border-radius: 6px;
    display: flex; flex-direction: column; align-items: center; gap: 3px; text-align: center;
    touch-action: manipulation; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none;
  }
  .port:hover { background: var(--line); }
  .port[aria-expanded="true"] { background: var(--line); box-shadow: inset 0 0 0 1px var(--action); }
  .port[aria-busy="true"] { opacity: .5; }
  .lights { display: flex; gap: 9px; height: 4px; }
  .light { width: 7px; height: 4px; border-radius: 1px; background: var(--light-off); }
  .light.absent { visibility: hidden; }
  .light.on { background: rgb(var(--color)); box-shadow: 0 0 5px 1px rgba(var(--color), .75); }
  .light.link { --color: var(--light-link); }
  .light.power { --color: var(--light-poe); }
  .light.busy { animation: traffic var(--pace) steps(2, jump-none) infinite; }
  @keyframes traffic { from { opacity: 1; } to { opacity: .3; } }
  .socket {
    position: relative; box-sizing: border-box; width: min(28px, 86%); aspect-ratio: 28 / 22; overflow: hidden;
    border: 1px solid var(--socket-edge); border-radius: 3px; background: var(--socket);
  }
  .socket::after { content: ""; position: absolute; inset: auto 25% 0; height: 32%; border-radius: 2px 2px 0 0; background: var(--latch); }
  .socket.sfp { aspect-ratio: 28 / 14; margin: 4px 0; }
  .socket.sfp::after { inset: 25% 12%; height: auto; border-radius: 1px; }
  .port.off .socket { opacity: .45; border-style: dashed; }
  .number { display: flex; flex-wrap: wrap; align-items: center; align-content: start; justify-content: center; gap: 0 2px; font-size: 11px; line-height: 14px; font-weight: 700; color: var(--faint); }
  .with-speeds .number { min-height: 24px; }
  .port.live .number { color: var(--text); }
  .number svg { flex: none; width: 10px; height: 10px; color: var(--faint); }
  .number svg.alert { color: var(--warn); }
  .speed { order: 1; width: 100%; font-size: 9px; line-height: 10px; color: var(--slow); }
  .label { width: calc(100% + 2px); margin: 0 -1px; font-size: 9px; letter-spacing: -.02em; line-height: 11px; color: var(--faint); overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: anywhere; }
  @container (min-width: 350px) {
    .labeled .speed { order: 0; width: auto; }
    .labeled .number { min-height: 0; flex-wrap: nowrap; }
  }
  @container (min-width: 480px) {
    .ports { --width: min(76px, (100cqw - 18px) / 12); }
    .ports.few { --width: min(76px, (100cqw - 6px) / 8); }
    .label, .speed { font-size: 11px; line-height: 13px; letter-spacing: 0; }
    .speed { order: 0; width: auto; }
    .ports .number { min-height: 0; font-size: 13px; line-height: 16px; flex-wrap: nowrap; }
    .number svg { width: 12px; height: 12px; }
  }

  .compact { --width: min(34px, (100cqw - 8px) / 12); gap: 12px 8px; }
  .compact .block { display: grid; grid-template-rows: auto auto; grid-auto-flow: column; gap: 4px 0; }
  .compact .port { gap: 2px; padding: 1px 0; }
  .compact .port:nth-child(odd) { flex-direction: column-reverse; }
  .compact .socket { width: min(24px, 88%); }
  .ports.compact .number { min-height: 0; font-size: 10px; line-height: 12px; gap: 0; }
  .compact .number svg { width: 8px; height: 8px; }
  .compact .live.slow .number { color: var(--slow); text-decoration: underline; }
  .compact .lights { gap: 3px; }
  .compact .light.absent { display: none; }
  @container (min-width: 640px) { .compact { --width: min(34px, (100cqw - 24px) / 24); } }

  .box { display: flex; flex-direction: column; gap: 8px; padding: 10px 12px; background: var(--panel); border: 1px solid var(--line); border-radius: 12px; font-size: 13px; line-height: 19px; }
  .box .title { font-size: 14px; font-weight: 700; border-radius: 4px; overflow-wrap: anywhere; }
  .box .state { color: var(--soft); }
  .values { display: flex; flex-wrap: wrap; gap: 4px 20px; }
  .values .stat span { font-size: 12px; font-weight: 400; color: var(--soft); }
  .answers { display: flex; justify-content: flex-end; gap: 8px; }
  .answer { min-height: 36px; padding: 0 14px; border-radius: 18px; font-weight: 700; color: var(--action); background: color-mix(in srgb, currentColor 14%, transparent); }
  .answer.danger { color: var(--danger); }

  .note { padding: 0 2px; font-size: 11px; line-height: 1.4; color: var(--faint); }
  .note p { margin: 0; white-space: pre-line; overflow-wrap: anywhere; }
  .actions { display: flex; flex-direction: column; gap: 8px; }
  .action {
    box-sizing: border-box; width: 100%; min-height: 40px; display: flex; align-items: center; gap: 8px; padding: 8px 12px;
    font-size: 13px; line-height: 18px; font-weight: 600; text-decoration: none; color: var(--action);
    background: var(--panel); border: 1px solid var(--line); border-radius: 12px;
  }
  .action svg { flex: none; width: 16px; height: 16px; }
  .action.on { color: var(--good); }
  .action.idle { color: var(--soft); }
  .action .side-text { margin-inline-start: auto; font-weight: 400; font-size: 12px; color: var(--faint); text-align: end; }
  .hint { color: var(--soft); font-size: 14px; line-height: 20px; }
  @media (prefers-reduced-motion: reduce) { .light.busy { animation: none; } }
`;

// --- Data ------------------------------------------------------------------------------------

/** Keep receiving what a command sends, also after Home Assistant restarts. Returns a function that stops it. */
const follow = (connection, message, onState, onError) => {
  let attempt = 0;
  let timer;
  let unsubscribe;

  const start = async () => {
    clearTimeout(timer);
    unsubscribe = undefined;
    const current = ++attempt;
    try {
      const stop = await connection.subscribeMessage(
        (state) => current === attempt && onState(state),
        message,
        { resubscribe: false },
      );
      if (current === attempt) unsubscribe = stop;
      else stop().catch(() => {});
    } catch (error) {
      if (current !== attempt) return;
      onError(error?.code);
      timer = setTimeout(start, RETRY_MS);
    }
  };

  connection.addEventListener("ready", start);
  start();
  return () => {
    attempt++;
    clearTimeout(timer);
    connection.removeEventListener("ready", start);
    unsubscribe?.().catch(() => {}); // fails if the connection is gone, and the subscription with it
  };
};
const naturally = new Intl.Collator("en", { numeric: true }).compare;

export const inOrder = (ports) =>
  [...ports].sort((a, b) =>
    a.number != null && b.number != null ? a.number - b.number : naturally(a.key, b.key),
  );

export const shortName = (port) => String(port.number ?? port.key.match(/\d+$/)?.[0] ?? port.key);

/** Return how long a light takes to blink once, in seconds: the more traffic, the faster. Without traffic, null. */
const paceOf = (port) => {
  const megabytes = ((port.rx ?? 0) + (port.tx ?? 0)) / 8e6;
  if (megabytes <= 0.005) return null;
  return Math.max(0.2, Math.min(1.2, 0.3 / Math.sqrt(megabytes))).toFixed(2);
};

const fire = (target, type, detail) =>
  target.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
const asWebAddress = (address) => (/^https?:\/\//i.test(address ?? "") ? address : null);

// --- Cards -----------------------------------------------------------------------------------

/**
 * What all cards share: live data, language, and drawing without losing a click or the keyboard focus.
 * A card adds _command(), the subscription for its data, _isChanged(before, hass) and _draw().
 */
export class LiveCard extends HTMLElement {
  constructor(styles = "") {
    super();
    this.attachShadow({ mode: "open" });
    this._content = html("div", { class: "content", onpointerdown: () => this._waitForRelease() });
    this._card = html("ha-card", {}, this._content);
    const style = document.createElement("style");
    style.textContent = STYLES + styles;
    this.shadowRoot.append(style, this._card);
  }

  set hass(hass) {
    const before = this._hass;
    this._hass = hass;
    this._follow();
    // This is set at every change of any entity: only draw again if it matters here.
    if (
      this._isChanged(before, hass) ||
      before?.themes?.darkMode !== hass.themes?.darkMode ||
      before?.locale?.language !== hass.locale?.language ||
      before?.user?.is_admin !== hass.user?.is_admin
    ) {
      this._render();
    }
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    this._follow();
    this._render();
  }

  disconnectedCallback() {
    this._stop?.();
    this._stop = this._following = undefined;
    clearTimeout(this._holding);
  }

  _follow() {
    const connection = this._hass?.connection;
    if (!this.isConnected || !connection || !this._config) return;
    const command = this._command();
    const subject = JSON.stringify(command);
    if (this._following?.connection === connection && this._following.subject === subject) return;
    this._stop?.();
    this._stop = undefined;
    if (this._following && this._following.subject !== subject) this._state = this._open = undefined;
    this._error = undefined;
    this._following = { connection, subject };
    if (!command) return;
    this._stop = follow(
      connection,
      command,
      (state) => {
        this._state = state;
        this._error = undefined;
        this._render();
      },
      (error) => {
        this._error = error;
        this._render();
      },
    );
  }

  get _language() {
    return this._hass?.locale?.language ?? "en";
  }

  _text(key, values) {
    return translate(this._language, key, values);
  }

  /** Do not draw while something is pressed: a new button in its place would never get the click. */
  _waitForRelease() {
    if (this._pressed) return;
    this._pressed = true;
    const release = () => {
      window.removeEventListener("pointerup", release);
      window.removeEventListener("pointercancel", release);
      // The click comes after the release.
      setTimeout(() => {
        this._pressed = false;
        if (!this._late) return;
        this._late = false;
        this._render();
      }, 50);
    };
    window.addEventListener("pointerup", release);
    window.addEventListener("pointercancel", release);
  }

  /** Draw everything again, and keep the keyboard focus where it was. */
  _render() {
    if (!this._config || !this._hass || !this.isConnected) return;
    if (this._pressed || this._choosing) {
      this._late = true;
      return;
    }
    const active = this.shadowRoot.activeElement;
    const focused = this._focusNext ?? active?.dataset.focus;
    const typed = active?.localName === "input" && focused === active.dataset.focus;
    const caret = typed && [active.selectionStart, active.selectionEnd];
    this._focusNext = undefined;
    this._card.classList.toggle("dark", Boolean(this._hass.themes?.darkMode));
    this._content.replaceChildren(...this._draw().filter(Boolean));
    if (focused) {
      const next = [...this._content.querySelectorAll("[data-focus]")].find((e) => e.dataset.focus === focused);
      next?.focus();
      if (caret) next?.setSelectionRange?.(...caret);
    }
  }

  /** How long the device has been running, and its address. */
  _drawFacts({ started, host }) {
    const uptime = started && formatDuration(this._language, (Date.now() - new Date(started)) / 1000);
    return html("div", { class: "status" }, separate([uptime && this._text("up", { time: uptime }), host]));
  }

  _drawRate(path, label, bits, named = false) {
    return html(
      "div",
      { class: "stat", title: this._text(label) },
      icon(path),
      named && html("span", {}, this._text(label)),
      html("bdi", {}, formatRate(this._language, bits)),
    );
  }

  /** Draw a box with answers below its content: [text, function, is it dangerous]. Escape closes it. */
  _drawBox(content, close, answers) {
    return html(
      "div",
      { class: "box", role: "group", onkeydown: (event) => event.key === "Escape" && close() },
      content,
      this._drawAnswers(answers),
    );
  }

  _drawAnswers(answers) {
    return html(
      "div",
      { class: "answers" },
      answers.map(([key, act, danger]) =>
        html(
          "button",
          { type: "button", class: `answer ${danger ? "danger" : ""}`, "data-focus": key, onclick: act },
          this._text(key),
        ),
      ),
    );
  }

  /** Open the page of a device in the settings. */
  _openDevice(id) {
    history.pushState(null, "", `/config/devices/device/${id}`);
    fire(window, "location-changed", { replace: false });
  }
}

class GrandstreamCard extends LiveCard {
  static getConfigForm() {
    const ports = { select: { multiple: true, custom_value: true, options: [] } };
    const helpers = {
      name: "nameHelp",
      image: "imageHelp",
      locked_ports: "portsHelp",
      poe_ports: "portsHelp",
      important_ports: "importantHelp",
      port_notes: "notesHelp",
    };
    return {
      schema: [
        { name: "device_id", required: true, selector: { device: { filter: { integration: "grandstream" } } } },
        { name: "name", selector: { text: {} } },
        { name: "note", selector: { text: { multiline: true } } },
        { name: "image", selector: { text: {} } },
        { name: "url", selector: { text: { type: "url" } } },
        { name: "legend", default: true, selector: { boolean: {} } },
        {
          name: "portSettings",
          type: "expandable",
          flatten: true,
          schema: [
            { name: "locked_ports", selector: ports },
            { name: "important_ports", selector: ports },
            { name: "poe_ports", selector: ports },
            { name: "port_notes", selector: { object: {} } },
          ],
        },
        {
          name: "powerSettings",
          type: "expandable",
          flatten: true,
          schema: [
            { name: "power_switch", selector: { entity: { domain: ["switch", "light", "input_boolean"] } } },
            { name: "power_tap_action", selector: { ui_action: {} } },
            { name: "power_sensor", selector: { entity: { domain: "sensor", device_class: "power" } } },
          ],
        },
      ],
      computeLabel: (field) => pageText(field.name),
      computeHelper: (field) => helpers[field.name] && pageText(helpers[field.name]),
    };
  }

  setConfig(config) {
    if (config.device_id != null && typeof config.device_id !== "string") {
      throw new Error("device_id must be the ID of a device");
    }
    for (const list of ["locked_ports", "important_ports", "poe_ports"]) {
      if (config[list] != null && !Array.isArray(config[list])) throw new Error(`${list} must be a list of ports`);
    }
    this._config = config;
    this._follow();
    this._render();
  }

  _command() {
    const id = this._config?.device_id;
    return id ? { type: "grandstream/subscribe_device", device_id: id } : null;
  }

  _isChanged(before, hass) {
    const { device_id: id, power_switch: outlet, power_sensor: meter } = this._config ?? {};
    const areaOf = (from) => from?.areas?.[from.devices?.[id]?.area_id];
    return (
      before?.devices?.[id] !== hass.devices?.[id] ||
      areaOf(before) !== areaOf(hass) ||
      before?.states?.[outlet] !== hass.states?.[outlet] ||
      before?.states?.[meter] !== hass.states?.[meter]
    );
  }

  getCardSize() {
    return 7;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _draw() {
    const id = this._config.device_id;
    const device = this._hass.devices?.[id];
    const hint = (key) => html("div", { class: "hint" }, this._text(key));
    this._content.className = "content";
    if (!id) return [hint("choose")];
    if (!isOurs(device)) return [hint("missing")];
    if (this._error === "unauthorized") return [hint("forbidden")];

    const kind = kindOf(device) ?? "switch";
    const outlet = this._hass.states?.[this._config.power_switch];
    const view = {
      device,
      kind,
      outlet,
      place: this._config.name || this._hass.areas?.[device.area_id]?.name || device.name_by_user || device.name || "",
      online: (this._state?.online ?? false) && outlet?.state !== "off",
      ports: this._describePorts(inOrder(this._state?.ports ?? [])),
    };
    this._content.classList.toggle("offline", Boolean(this._state) && !view.online);
    return [
      this._drawHeader(view),
      view.ports.length ? this._drawPanel(view) : null,
      this._drawPortBox(view),
      this._drawNote(view),
      this._drawActions(view),
    ];
  }

  /** Add what only this card knows: the role of a port, from its settings. */
  _describePorts(ports) {
    const shorts = ports.map(shortName);
    return ports.map((port, index) => {
      const names = [port.key, port.name];
      // Two sockets can have the same number, such as "GE 1" and "SFP 1": then only the full name tells them apart.
      if (shorts.indexOf(shorts[index]) === shorts.lastIndexOf(shorts[index])) names.push(shorts[index]);
      const listed = (list) => (list ?? []).some((item) => names.includes(String(item)));
      const off = port.enabled === false;
      const locked = port.internet || listed(this._config.locked_ports);
      const live = Boolean(port.link) && !off;
      // What the device tells wins. Without it, a port from the settings counts while it has a link.
      const poe = listed(this._config.poe_ports);
      const powers = port.powering ?? poe;
      return {
        ...port,
        short: shorts[index],
        off,
        live,
        slow: Boolean(port.speed) && port.speed < GIGABIT,
        locked,
        important: port.internet || listed(this._config.important_ports),
        powers,
        powerLight: powers && (port.powering != null || live),
        canPower: poe || Boolean(port.poe),
        note: Object.entries(this._config.port_notes ?? {}).find(([name]) => names.includes(name))?.[1],
        // The integration refuses to turn off the internet connection. Turning on is always possible.
        controllable: Boolean(port.switch) && port.enabled != null && (off || !locked),
      };
    });
  }

  _drawHeader({ device, kind, outlet, place, online, ports }) {
    const bad = online ? ports.filter((port) => port.important && !port.live) : [];
    let headline = this._text("online");
    let tone = bad.length ? "warn" : "";
    if (outlet?.state === "off") [headline, tone] = [this._text("powerOff"), "idle"];
    else if (!this._state) [headline, tone] = [this._text("loading"), "idle"];
    else if (!online) [headline, tone] = [this._text("offline"), "idle"];
    else if (kind !== "access-point" && ports.length) {
      headline = this._text("connectedPorts", { count: ports.filter((port) => port.live).length, total: ports.length });
    }
    const silent = this._state && outlet?.state !== "off" && this._text("silent");
    const image = this._config.image;
    const picture = image
      ? html("img", { class: "picture", src: image, alt: "" })
      : drawDevice(kind, online, ports, (port) => port.live);
    const problems = bad.flatMap((port, i) => [
      i ? ", " : null,
      html("bdi", {}, port.name),
      ` ${this._text(port.off ? "off" : "noLink")}`,
    ]);
    const parts = [
      html("div", { class: "top-row" }, picture, this._drawStats(online, ports)),
      html("div", { class: "where" }, separate([`Grandstream ${device.model ?? ""}`.trim(), place])),
      html("div", { class: `headline ${tone}` }, headline),
      online ? this._drawFacts(this._state) : html("div", { class: "status" }, silent),
      bad.length > 0 && html("div", { class: "warning" }, icon(WARNING), html("span", {}, problems)),
    ];
    if (!this._hass.user?.is_admin) return html("div", { class: "header" }, parts);
    const open = () => this._openDevice(device.id);
    return html("button", { class: "header", type: "button", "data-focus": "header", onclick: open }, parts);
  }

  /** The upper corner: the power consumption if chosen, else the internet traffic of a router. */
  _drawStats(online, ports) {
    const meter = this._hass.states?.[this._config.power_sensor];
    if (meter && !Number.isNaN(parseFloat(meter.state))) {
      return html(
        "div",
        { class: "stats" },
        html("div", { class: "watts" }, html("bdi", {}, this._hass.formatEntityState?.(meter) ?? meter.state)),
        html("div", { class: "stat-label" }, this._text("power")),
      );
    }
    const internet = online && ports.find((port) => port.internet && port.live);
    if (!internet) return null;
    return html(
      "div",
      { class: "stats" },
      html("div", { class: "stat-label" }, this._text("internet")),
      this._drawRate(DOWN, "download", internet.rx),
      this._drawRate(UP, "upload", internet.tx),
    );
  }

  _drawPanel({ online, ports }) {
    const compact = ports.length > LABELED;
    const size = compact ? LABELED : 4;
    const blocks = [];
    for (const group of [ports.filter((port) => !port.sfp), ports.filter((port) => port.sfp)]) {
      for (let i = 0; i < group.length; i += size) blocks.push(group.slice(i, i + size));
    }
    const layout = [
      "labeled",
      ports.length <= 8 && "few",
      online && ports.some((port) => port.live && port.slow) && "with-speeds",
    ]
      .filter(Boolean)
      .join(" ");
    const order = blocks.flat();
    const current = order.find((port) => port.key === (this._open ?? this._current)) ?? order[0];
    return html(
      "div",
      { class: "panel" },
      html("div", { class: "lamp" }, html("span", { class: `light link ${online ? "on" : ""}` }), this._text("power")),
      html(
        "div",
        { class: "area" },
        html(
          "div",
          {
            class: `ports ${compact ? "compact" : layout}`,
            role: "toolbar",
            "aria-label": this._text("ports"),
            onkeydown: (event) => this._onKey(event, order),
          },
          blocks.map((block) =>
            html(
              "div",
              { class: "block", role: "presentation" },
              block.map((port) => this._drawPort(port, online, compact, port === current)),
            ),
          ),
        ),
      ),
    );
  }

  _onKey(event, ports) {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    const from = ports.findIndex((port) => `port ${port.key}` === event.target.dataset.focus);
    if (!step || from < 0) return;
    event.preventDefault();
    this._current = ports[(from + step + ports.length) % ports.length].key;
    this._focusNext = `port ${this._current}`;
    if (this._open) this._open = undefined;
    this._render();
  }

  _describe(port) {
    if (port.off) return this._text("turnedOff");
    if (port.link == null) return this._text("unknown");
    if (!port.link) return this._text("notConnected");
    return port.speed ? formatSpeed(this._language, port.speed) : this._text("connected");
  }

  _drawPort(port, online, compact, current) {
    const live = online && port.live;
    const pace = live ? paceOf(port) : null;
    const facts = [
      port.name,
      port.internet && this._text("internet"),
      online ? this._describe(port) : this._text("offline"),
      port.powers && formatPoe(this._language, online ? port.power : null),
      port.locked && this._text("locked"),
      online && port.problem && this._text("problem"),
    ];
    const label = facts.filter(Boolean).join(", ");
    const speed = live && port.slow && !compact && `${port.speed}M`;
    const caption = port.off ? this._text("off") : (port.label ?? (port.internet ? this._text("internet") : ""));
    const open = this._open === port.key;
    const stopHolding = () => clearTimeout(this._holding);
    return html(
      "button",
      {
        type: "button",
        class: `port ${live ? "live" : ""} ${port.slow ? "slow" : ""} ${port.off ? "off" : ""}`,
        "aria-label": label,
        "aria-expanded": String(open),
        "aria-busy": this._busy === port.key && "true",
        title: label,
        tabindex: current ? "0" : "-1",
        "data-focus": `port ${port.key}`,
        onpointerdown: (event) => {
          this._held = false;
          stopHolding();
          if (event.button) return;
          this._holding = setTimeout(() => {
            this._held = true;
            this._showDetails(port);
          }, HOLD_MS);
        },
        onpointerup: stopHolding,
        onpointerleave: stopHolding,
        onpointercancel: stopHolding,
        oncontextmenu: (event) => event.preventDefault(), // a long press on a phone
        onclick: () => {
          if (this._held) this._held = false;
          else this._tap(port);
        },
      },
      html(
        "span",
        { class: "lights" },
        html("span", {
          class: `light link ${live ? "on" : ""} ${pace ? "busy" : ""}`,
          style: pace && `--pace: ${pace}s`,
        }),
        html("span", { class: `light power ${port.canPower ? "" : "absent"} ${online && port.powerLight ? "on" : ""}` }),
      ),
      html("span", { class: `socket ${port.sfp ? "sfp" : ""}` }),
      html(
        "span",
        { class: "number" },
        port.short,
        speed && html("span", { class: "speed" }, speed),
        port.internet ? icon(GLOBE) : port.locked && icon(LOCK),
        online && port.problem && icon(WARNING, "alert"),
      ),
      !compact && html("span", { class: "label", dir: "auto" }, caption),
    );
  }

  _showDetails(port) {
    if (port.entity) fire(this, "hass-more-info", { entityId: port.entity });
    else this._show(port.key);
  }

  _show(key) {
    this._open = key;
    this._current = key ?? this._current;
    this._render();
  }

  _tap(port) {
    if (this._busy) return;
    if (this._open === port.key) {
      this._show(undefined);
      return;
    }
    this._focusNext = port.controllable ? "cancel" : undefined;
    this._show(port.key);
  }

  /** Details of the port that was tapped, with the question if it can be turned off or on. */
  _drawPortBox({ online, ports }) {
    const port = ports.find((item) => item.key === this._open);
    if (!port || !online) return null;
    const facts = [
      port.internet && this._text("internet"),
      this._describe(port),
      port.powers && formatPoe(this._language, port.power),
      port.problem && this._text("problem"),
    ];
    const title = port.entity
      ? html(
          "button",
          { type: "button", class: "title", dir: "auto", "data-focus": "title", onclick: () => this._showDetails(port) },
          port.name,
        )
      : html("div", { class: "title", dir: "auto" }, port.name);
    const close = () => {
      this._focusNext = `port ${port.key}`;
      this._show(undefined);
    };
    const content = [
      html("div", {}, title, html("div", { class: "state" }, separate(facts))),
      port.live &&
        html(
          "div",
          { class: "values" },
          this._drawRate(DOWN, port.internet ? "download" : "received", port.rx, true),
          this._drawRate(UP, port.internet ? "upload" : "sent", port.tx, true),
        ),
    ];
    if (!port.controllable) {
      return this._drawBox(content, close, [["close", close]]);
    }
    const question = this._text(port.off ? "askOn" : "askOff", { port: port.name });
    return this._drawBox(
      [...content, html("div", {}, question, port.note && !port.off ? ` ${port.note}` : null)],
      close,
      [
        ["cancel", close],
        [port.off ? "turnOn" : "turnOff", () => this._setEnabled(port, port.off), !port.off],
      ],
    );
  }

  _drawNote({ online, ports }) {
    const lines = [];
    if (this._config.legend !== false && ports.length) {
      lines.push("legendLink");
      if (ports.some((port) => port.powering != null)) lines.push("legendPoeReported");
      else if (ports.some((port) => port.powers)) lines.push("legendPoe");
      lines.push(ports.some((port) => port.controllable) ? "legendControl" : "legendDetails");
      if (ports.some((port) => port.locked && port.switch)) lines.push("legendLocked");
      if (online && ports.some((port) => port.problem)) lines.push("legendProblem");
    }
    if (!this._config.note && !lines.length) return null;
    return html(
      "div",
      { class: "note" },
      this._config.note && html("p", { dir: "auto" }, this._config.note),
      lines.length > 0 && html("p", {}, lines.map((key) => this._text(key)).join(" ")),
    );
  }

  _drawActions({ device, outlet, place }) {
    const rows = [];
    if (outlet) {
      const on = outlet.state === "on";
      const close = () => {
        this._askingPower = false;
        this._focusNext = "outlet";
        this._render();
      };
      const press = () => {
        const action = this._config.power_tap_action;
        if (action) {
          fire(this, "hass-action", { config: { entity: outlet.entity_id, tap_action: action }, action: "tap" });
          return;
        }
        this._askingPower = !this._askingPower;
        if (this._askingPower) this._focusNext = "cancel";
        this._render();
      };
      rows.push(
        html(
          "button",
          { type: "button", class: `action ${on ? "on" : "idle"}`, "data-focus": "outlet", onclick: press },
          icon(PLUG),
          this._text(on ? "powerOn" : "powerOff"),
          html("span", { class: "side-text" }, html("bdi", {}, outlet.attributes.friendly_name ?? "")),
        ),
      );
      if (this._askingPower) {
        const question = this._text(on ? "askPowerOff" : "askPowerOn", { device: place });
        const act = () => {
          this._call("homeassistant", on ? "turn_off" : "turn_on", outlet.entity_id);
          close();
        };
        rows.push(this._drawBox([question], close, [["cancel", close], [on ? "turnOff" : "turnOn", act, on]]));
      }
    }
    const address = asWebAddress(this._config.url) ?? asWebAddress(device.configuration_url);
    if (address) {
      rows.push(
        html(
          "a",
          { class: "action", href: address, target: "_blank", rel: "noopener noreferrer", "data-focus": "web" },
          icon(GLOBE),
          this._text("webPage"),
        ),
      );
    }
    return rows.length ? html("div", { class: "actions" }, rows) : null;
  }

  async _call(domain, service, entityId) {
    try {
      await this._hass.callService(domain, service, { entity_id: entityId });
    } catch {
      // Home Assistant shows the reason itself.
    }
  }

  async _setEnabled(port, enabled) {
    this._busy = port.key;
    this._focusNext = `port ${port.key}`;
    this._show(undefined);
    await this._call("switch", enabled ? "turn_on" : "turn_off", port.switch);
    this._busy = undefined;
    this._render();
  }
}

window.customCards = window.customCards || [];
for (const kind of Object.keys(ICONS)) {
  const type = `grandstream-${kind}-card`;
  const card = class extends GrandstreamCard {
    static getStubConfig(hass) {
      const device = Object.values(hass.devices ?? {}).find((item) => kindOf(item) === kind);
      return { device_id: device?.id ?? "" };
    }
  };
  interfaceReady.then(() => customElements.get(type) ?? customElements.define(type, card));
  window.customCards.push({
    type,
    get name() {
      return pageText(kind);
    },
    get description() {
      return pageText("description");
    },
    preview: true,
    documentationURL: DOCUMENTATION,
    getEntitySuggestion: (hass, entityId) => {
      const deviceId = hass.entities?.[entityId]?.device_id;
      return kindOf(hass.devices?.[deviceId]) === kind
        ? { config: { type: `custom:${type}`, device_id: deviceId } }
        : null;
    },
  });
}
