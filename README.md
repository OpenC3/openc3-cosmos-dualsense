# OpenC3 COSMOS DualSense Plugin

This plugin provides a target and interface to connect to a Sony PS5 DualSense Controller
Requires COSMOS 8.0 or later

## Upload plugin

1. Go to localhost:2900/tools/admin
1. Click the paperclip icon and choose your plugin.gem file
1. Fill out plugin parameters
1. Click Install

## Supported Controllers

Choose the controller with the `dual_sense_version` plugin variable (or let discovery pick it):

| Setting | Controller | USB Product ID | COSMOS Target |
| --- | --- | --- | --- |
| 5 | DualSense (PS5) | 0x0CE6 | DUALSENSE |
| 5edge | DualSense Edge (PS5) | 0x0DF2 | DUALSENSE |
| 4 | DualShock 4 v1 (PS4) | 0x05C4 | DUALSHOCK4 |
| 4v2 | DualShock 4 v2 (PS4) | 0x09CC | DUALSHOCK4 |

Both work over USB or Bluetooth. `dual_sense_serial_num` is the controller's Bluetooth address, such as
`4C:B9:9B:D8:94:D4`, and finds it over USB too. Discovery only lists controllers which are connected over Bluetooth.
To use the first controller found instead, set it to `None`.

Report formats, Bluetooth CRCs and feature reports are handled by
`dualsense_protocol.py` / `dualshock4_protocol.py`, which run as a BRIDGE_PROTOCOL on the bridge host next to the controller.

## Ontologies

Every controller implements these standard ontologies, so anything written for them works with any of the controllers:

| Ontology | Packet | Source |
| --- | --- | --- |
| GAMEPAD | GAMEPAD_STATE | STATE, or BTSTATE until the controller switches to full reports |
| BATTERY | BATTERY_STATUS | STATE |
| IMU | IMU_STATUS | STATE |

Items the controller doesn't have or report are null: the mute button on the DualShock 4 and in BTSTATE, and the paddles and
function buttons on everything but the DualSense Edge.

With the controller lying flat, X of the IMU is right, Y is up, and Z is toward you. Its values use the sensor's nominal scale
instead of the controller's own calibration, so expect them to be off by a few percent.

Every controller also accepts these standard commands:

| Ontology | Command | Sent as |
| --- | --- | --- |
| GAMEPAD | GAMEPAD_RUMBLE | SET_RUMBLE |
| LIGHT | LIGHT_ON, LIGHT_OFF, LIGHT_SET_COLOR | SET_LIGHTBAR |

LIGHT_ON shows blue, because the controller doesn't say which color it had. Over Bluetooth, a DualSense only changes its light bar
after SET_LIGHTBAR_SETUP. On DualSense firmware before 0x0215 (see FIRMWARE_INFO), GAMEPAD_RUMBLE does nothing. Send SET_RUMBLE
with COMPATIBLE_VIBRATION ENABLED instead.

## Dashboards

Both targets come with two dashboards, which use the standard Gamepad, Battery, IMU and Light panels:

| Dashboard | Shows |
| --- | --- |
| Controller | Buttons, sticks, triggers, battery, what's plugged in, motion, and graphs |
| Lights and Feedback | Commands for the lights and rumble, and for the DualSense's microphone and adaptive triggers |

Over USB, a DualSense sends 250 packets a second and the graphs draw every one of them. Keep the dashboard's time range to a
few minutes, because longer ones use a lot of the browser's memory.

## DualSense Telemetry

| Packet | Source |
| --- | --- |
| STATE | Full input report (USB 0x01 / Bluetooth 0x31): sticks, triggers, all buttons (incl. Edge paddles/Fn), gyro, accelerometer, 2-point touchpad, adaptive trigger status, battery, plug/charge status |
| BTSTATE | Bluetooth simple input report 0x01. The plugin automatically switches Bluetooth controllers to full STATE reports |
| CALIBRATION | Feature report 0x05 - motion sensor calibration |
| PAIRING_INFO | Feature report 0x09 - controller MAC address |
| FIRMWARE_INFO | Feature report 0x20 - firmware build and versions |

## DualSense Commands

SET_LIGHTBAR, SET_LIGHTBAR_SETUP, SET_PLAYER_LEDS, SET_MUTE_LED, SET_MIC_MUTE, SET_RUMBLE, SET_LEFT_TRIGGER,
SET_RIGHT_TRIGGER, TRIGGERS_OFF, SET_STATE (every output report field), ENABLE_FULL_REPORTS, GET_CALIBRATION,
GET_PAIRING_INFO, GET_FIRMWARE_INFO

## DualShock 4 Telemetry

| Packet | Source |
| --- | --- |
| STATE | Full input report (USB 0x01 / Bluetooth 0x11): sticks, triggers, buttons, gyro, accelerometer, touchpad (3 touch reports over USB, 4 over Bluetooth), battery, plug status |
| BTSTATE | Bluetooth simple input report 0x01. The plugin automatically switches Bluetooth controllers to full STATE reports |
| CALIBRATION | Feature report 0x02 (Bluetooth 0x05) - motion sensor calibration |
| PAIRING_INFO | Feature report 0x12 - controller and host MAC addresses (USB only) |
| FIRMWARE_INFO | Feature report 0xA3 - firmware build and versions |

## DualShock 4 Commands

SET_LIGHTBAR, SET_LIGHTBAR_BLINK, SET_RUMBLE, SET_STATE (every output report field), GET_CALIBRATION,
GET_PAIRING_INFO, GET_FIRMWARE_INFO
