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

## Controls

Each fireplace shows up as a device with two controls you can put on any
dashboard:

| Control | What it does |
|---|---|
| **Fire** (`light.fireplace`) | On/off, a brightness slider and a colour wheel, like any colour light. Changes apply while the fire is burning |
| **Crackle** (`number.fireplace_crackle`) | 0 = a steady glow, 50 = a natural flicker, 100 = a wild, crackling fire |

Brightness, colour and crackle are remembered across restarts. If the fire was
burning when Home Assistant stopped, it lights again when Home Assistant comes
back.

**The fire stays on until you turn it off.** If the connection to the bridge
drops, the bridge reboots, or a bar gets switched off, the light stays on in
Home Assistant and the fire comes back by itself. It retries after 5, 10, 20
and 30 seconds, then once a minute. While it's retrying, the light's
`streaming` attribute is `false` and `last_error` says why.

Because the fire is a light, automations can set it the same way, for example
`light.turn_on` with `rgb_color: [255, 60, 20]` and `brightness: 200`.

## Settings

Open the integration and click **Configure**:

| Setting | What it does |
|---|---|
| Same flame on every light | Off lets each light flicker on its own |
| Turn the lights off when the fire stops | When you turn the fire off. Off leaves them on at their normal colour |
| Turn the fire off after | Auto-off timer in minutes; 0 means never |

## Things to know

- **One stream per bridge.** A Hue bridge runs one entertainment stream at a
  time. If a Hue Sync Box or the Hue Sync app is streaming, the fire won't
  start. If one of them starts while the fire is burning, the fire steps aside
  within about 10 seconds and waits, and it comes back by itself once the other
  app stops. It never takes the stream away from another app.
- **Upgrading from 1.0:** the `switch.fireplace` switch is replaced by
  `light.fireplace`. Update any automations or dashboards that used the switch.
- **Icon:** the integration ships its own flame icon in `brand/`. Home
  Assistant 2026.3 and later shows it on the Integrations page; older versions
  show a placeholder.
- To set up a second fireplace, add the integration again and pick another area.

## Credits

The flame animation comes from
[hue-fireplace](https://github.com/thijsputman/hue-fireplace) by Thijs Putman
(BSD-3-Clause). Streaming uses the
[hue-entertainment](https://github.com/music-assistant/hue-entertainment)
library from the Music Assistant project (Apache-2.0).
