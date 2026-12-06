# Hue Fireplace

A flickering fire for Philips Hue lights in Home Assistant. Built for older Hue
Play bars that don't have the built-in Candle or Fireplace effects, but it works
with any colour Hue light you can put in an entertainment area.

It streams the fire over the Hue Entertainment API (the same channel the Hue
Sync apps use), so the flicker runs about 25 times a second without flooding
Home Assistant's database or slowing down your other Hue lights.

## Before you start

In the Hue app, go to **Settings > Entertainment areas** and create an area
(for example "Fireplace") with the lights you want to flicker.

## Install

1. In Home Assistant, go to **Settings > Marketplace**.
2. Open the three-dot menu, choose **Custom repositories**, and add
   `https://github.com/chavvyprophecy/ha-hue-fireplace` as an **Integration**.
3. Find **Hue Fireplace** in the Marketplace and install it, then restart Home
   Assistant.
4. Go to **Settings > Devices & services > Add integration > Hue Fireplace**.
5. Enter your bridge's IP address, press the link button on the bridge when
   asked, and pick your entertainment area.

You get a switch named after the entertainment area (for example
`switch.fireplace`) that you can use on dashboards, in automations and with
voice assistants.

## Settings

Open the integration and click **Configure**:

| Setting | What it does |
|---|---|
| Brightness | 100% is a low ember glow. Try 150 to 200% for a brighter fire |
| Same flame on every light | Off lets each light flicker on its own |
| Turn the lights off when the fire stops | Off leaves them on at their normal colour |
| Turn the fire off after | Auto-off timer in minutes; 0 means never |

## Things to know

- **One stream per bridge.** A Hue bridge runs one entertainment stream at a
  time. If a Hue Sync Box or the Hue Sync app is streaming, the fire won't
  start. If one of them starts while the fire is burning, the fire switch turns
  itself off within about 10 seconds, and the reason appears in the switch's
  `last_error` attribute.
- To set up a second fireplace, add the integration again and pick another area.

## Credits

The flame animation comes from
[hue-fireplace](https://github.com/thijsputman/hue-fireplace) by Thijs Putman
(BSD-3-Clause). Streaming uses the
[hue-entertainment](https://github.com/music-assistant/hue-entertainment)
library from the Music Assistant project (Apache-2.0).
