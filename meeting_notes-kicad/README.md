# CM4 Lite Wi-Fi meeting notes carrier

This is the KiCad 9 project for the meeting recorder carrier. It takes a Raspberry Pi CM4 Lite **Wi-Fi**, boots from microSD, and adds a microphone, OLED, record button, and battery so the [recording software](../meeting_notes-software/README.md) can run on the module.

The board is based on [Shawn Hymel's CM4 base carrier](https://github.com/ShawnHymel/rpi-cm4-base-carrier), with a charging circuit inspired by [TN Deck](https://github.com/sb-ocr/tndeck). It is a first PCB, not a production design. Use it at your own risk; the [root README](../README.md) has the full disclaimers ;)

<p align="center"><img src="../docs/pcb-3d-top.png" width="80%" alt="3D view of the carrier"></p>

## What's on the board

| Role | Part | Notes |
| --- | --- | --- |
| Compute | Raspberry Pi CM4 Lite Wi-Fi | No eMMC. Boots from the microSD slot. |
| Record button | SW1 (E-Switch TL3305) | Starts and stops recording. |
| Power switch | S1 (C&K JS102011SCQN) | Cuts power in hardware (yep that's an aggressive shutdown..). |
| Microphone | MK1, TDK ICS-43434 (I²S) | Left channel. Careful with the mic hole in the board :) |
| Display | Brd1, Joy-IT SBC-OLED01 | SSD1306 128 × 64 over I²C. |
| Battery gauge | U2, MAX17048 | Battery state of charge on I²C. |
| Charger | U4, BQ25616 | Single Li-ion cell, configured in hardware. |
| 5.1 V boost | U3, TPS61235P | Powers the CM4 from the cell. |
| USB-C | J2 | 5 V / 3 A supply and charging. Used for power only. |

The battery and display can be left off. USB-C still powers the CM4; recording still works.
