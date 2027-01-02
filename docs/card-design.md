# Card design

The standard for the dashboard cards in `custom_components/grandstream/frontend`. Routers, switches and access points share one template in `cards.js`, so that a new model needs no new card. The [network map](#network-map) in `map.js` and the [network health](#network-health) in `health.js` have their own. For how to use the cards, see the [README](../README.md#dashboard-cards).

## Principles

1. **The card looks like the device.** Ports are sockets with lights, in the order printed on the device.
2. **The headline answers "is it fine?"** in one line, readable from a distance.
3. **Only show what is known.** Nothing is guessed: a missing value is a dash or is left out. The only exception is a likely connection on the map, which is marked. What the user told the card, such as which ports power a device, is explained as such.
4. **Nothing is cut off by accident.** Everything that interrupts a connection asks first and says what stops.

## Template

From top to bottom. A part without content is left out, and the order never changes.

| # | Part | Content |
|---|---|---|
| 1 | Picture | The drawing for the kind of device, or the user's own picture |
| 2 | Corner | Power consumption if chosen, else internet traffic for a router |
| 3 | Identity | `GRANDSTREAM <model> · <name, area or device name>` |
| 4 | Headline | `6 of 8 connected`, or `Online` for an access point |
| 5 | Status | Running time and address |
| 6 | Warning | Every important port that is off or has no link |
| 7 | Panel | Power light and ports |
| 8 | Details | Only for the port that was tapped: speed, traffic, question |
| 9 | Note | The user's note, then the explanation of the lights |
| 10 | Actions | Power outlet, web page |

## States

| State | Headline | Rest of the card |
|---|---|---|
| Fine | Green | |
| Important port off or without link | Orange | Warning line |
| Loading | Grey, `Loading…` | |
| No answer | Grey, `Offline` | Picture faded, all lights off, last known ports stay |
| Outlet off | Grey, `Power off` | The same |
| No device, removed device, no permission | | One sentence instead of the template |

## Ports

| Part of a port | Rule |
|---|---|
| Left light | Green with link. Blinks with traffic: once in `0.3 / √(MB/s)` seconds, between 0.2 and 1.2 |
| Right light | Yellow while the port supplies power, if the device reports it. Else yellow with link, if the user marked the port as powering a device. Unlit on other sockets that can. Absent on sockets that can't |
| Socket | RJ45 with a latch, SFP flatter. Faded and dashed when turned off |
| Number | As printed on the device. Bright with link, else grey |
| Speed | Only below 1 Gbit/s: `100M`, `10M` |
| Symbol | Globe for the internet port, lock for other locked ports |
| Mark | Orange triangle after the number and symbol if the integration found a problem on the port. Not while the device is offline. The explanation then says what it means |
| Label | `off`, else the name the user gave the link entity, else `Internet` for that port |

The number of ports decides the layout:

| Ports | Layout | Examples |
|---|---|---|
| 1 to 8 | One row, in groups of 4 | GWN7711P, access points |
| 9 to 12 | Groups of 4, eight per row, or one row on a wide card | GWN7003 |
| More than 12 | Two rows as on a rack switch, odd numbers on top, in blocks of 12. No labels, and a slow port has a yellow, underlined number | GWN7803, GWN7806 |

SFP sockets always form a group of their own after the RJ45 sockets. The panel runs from left to right in every language, because the sockets of a device do.

## Network map

The map follows the same principles, colours, sizes and texts. All cards extend `LiveCard`, which holds what they share: following the data, waiting with a redraw while something is pressed, and the details box.

| # | Part | Content |
|---|---|---|
| 1 | Title | `Network map`, or the user's title |
| 2 | Headline | `6 of 6 online`, orange if one is offline |
| 3 | Tree | Internet, router, and every device below the one that leads to it |
| 4 | Unknown | Devices without a known connection, and when the first ones show up. No lines between them |
| 5 | Details | Only for the line or port that was tapped, with the name and the choice for administrators |
| 6 | Explanation | Colours and lines |

- **Width decides the layout:** a tree if every device at the bottom has a column of 176, else an indented list. A branch gets room by the number of devices at its bottom.
- **A device** has the same picture, identity, headline and status as on its own card, with the texts beside the picture or below it. An access point has its number of clients as the headline.
- **A line** runs without a gap from device to device, 3 wide, with the port numbers at both ends. A port without a known device is a plug inside its device.
- **A found connection and one set by hand look the same.** The details say which it is.
- **A likely connection has a "?"** beside its line, and the explanation says what that means.
- **A problem has an orange triangle**, beside the line if either end is affected, else inside the plug.
- **While a list of choices is open or a name is typed**, the map is not redrawn, for at most 30 seconds. What was typed stays.

## Network health

This card follows the same principles, colours, sizes and texts. The integration judges, in `health/`; the card only shows the result and never works out a score itself.

| # | Part | Content |
|---|---|---|
| 1 | Title | `Network health`, or the user's title |
| 2 | Headline | Symbol, score and word: `49 Poor` |
| 3 | Status | Number of problems, and `Last 7 days`, which opens the chart |
| 4 | Warning | Devices that don't answer |
| 5 | Parts | Reliability, Internet, Wi-Fi: a tile each, with score, symbol and word. A part that nothing reports is left out |
| 6 | Problems | Serious ones first. Three, then `2 more` |
| 7 | Wi-Fi channels | `Overlap` or `No overlap`, and the channels per band when opened |
| 8 | Note | Devices that are still learning, and a missing latency sensor |

| Level | Score | Symbol | Colour |
|---|---|---|---|
| Good | From 80 | Circle with a check mark | `--good` |
| Fair | From 50 | Triangle | `--warn` |
| Poor | Below 50 | Octagon | `--danger` |

A serious problem has the symbol and colour of Poor, any other those of Fair.

| State | Headline | Rest of the card |
|---|---|---|
| All devices learning | Grey, `Learning (day 2 of 3)` | One sentence on when the score starts, no parts |
| Some devices learning | The score of the others | The note tells how many are missing |
| No score for another reason | Grey, `No score` | |
| No problem, every score good | The score | `Everything looks fine`, but not while a device doesn't answer |
| No problem, but a lower score | The score | A hint to tap a part with a low score |
| No history | | No `Last 7 days`. Also if the user may not see every device, because the history is about all of them |

- **One box is open at a time**, directly below what opened it.
- **The chart** always goes from 0 to 100 and from left to right, in every language. A missing hour is a gap in the line, never a guess. The pointer or the arrow keys show the time and score of an hour.
- **The texts of a problem** are the ones of its repair, from `translations/`. Only bold, paragraphs and numbered lists are drawn, as elements and never as HTML.
- **Overlapping channels are information**, not a problem: they don't change the score, because nobody knows if the access points hear each other.

## Interaction

| Input | Result |
|---|---|
| Tap or Enter on a port | Opens the details, or closes them |
| … if the port can be turned off or on | The details also ask, and the focus starts on **Cancel** |
| Hold a port | More information in Home Assistant |
| Arrow keys | Next or previous port. The ports are one stop for the Tab key |
| Escape | Closes the details and returns to the port |
| Tap the top | Device page, for administrators. On the health card, the last 7 days |
| Arrow keys, Home and End in the chart | Another hour |

- The internet port and locked ports can't be turned off, but can be turned on again.
- The question says what stops: the general sentence, then the user's note about that port.
- A card must not be redrawn while something is pressed, or the click is lost.

## Colours and sizes

The colours are fixed instead of taken from the theme, because the lights need a known background. The dark palette applies when Home Assistant is in dark mode.

| Role | Dark | Light |
|---|---|---|
| `--card` | `#161b22` | `#ffffff` |
| `--panel` | `#1c2128` | `#f3f5f7` |
| `--text` | `#c9d1d9` | `#24292f` |
| `--soft`: status | `#8b949e` | `#57606a` |
| `--faint`: identity, labels, note | `#7d8894` | `#656d76` |
| `--good`: headline, outlet on, Good | `#34d399` | `#047857` |
| `--warn`: headline, warning, mark, Fair | `#fb923c` | `#c2410c` |
| `--slow`: speed below 1 Gbit/s, watts | `#facc15` | `#854d0e` |
| `--action`: links, focus | `#58a6ff` | `#0969da` |
| `--danger`: turn off, Poor | `#ff7b72` | `#b42318` |
| `--light-link` | `#4ade80` | `#16a34a` |
| `--light-poe` | `#facc15` | `#eab308` |

| Element | Size |
|---|---|
| Card | Radius 24, padding 14, 10 between the parts |
| Panel, details, actions | Radius 12, border of 1 |
| Picture | 137 × 56 |
| Identity | 11, uppercase, letter spacing 0.1 em |
| Headline | 22, weight 800 |
| Status, warning | 12 |
| Socket | 28 × 22, SFP 28 × 14, smaller if the card is narrow |
| Light | 7 × 4 with a glow |
| Action | At least 40 high |

## Accessibility and languages

- Colour is never the only sign: every port has a spoken description with its name, state, speed and lock, which is also its tooltip.
- Lights don't blink if the system asks for reduced motion.
- Every text is in `TEXTS`, in English and Hebrew. Speeds keep English units in Hebrew.
- Names come from devices and users: add them as text, never as HTML, and isolate their direction with `<bdi>`.

## Adding a model

Most models need nothing: the card takes the kind, ports, numbers and sockets from the integration. Otherwise:

1. **Sockets that can power a device:** add the model to `_POE_PORTS` in `entity.py` if its data sheet says which.
2. **A new kind of device:** add a drawing and a line to the table of headlines. Don't change the order of the parts.
3. **Pictures:** draw them. Don't add photos from Grandstream, which are not ours to distribute.

New information, such as the number of Wi-Fi clients, goes into the corner if it is one number, and into an action row if it leads somewhere.

Check a change at 340, 500 and 900 pixels wide, with 2, 8, 11, 28 and 52 ports, in dark, light and Hebrew, online and offline. Check the map at the same widths, with known and unknown connections. Check the health card at the same widths, in every state above and with each box open.
