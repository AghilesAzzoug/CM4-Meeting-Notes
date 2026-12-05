# Third-party notices

The project uses separate licenses for its own [software](meeting_notes-software/LICENSE) and [hardware contributions](meeting_notes-kicad/LICENSE). The materials below carry their own terms.

## Hardware design sources

- **Raspberry Pi CM4 Base Carrier by Shawn Hymel.** This project adapts the carrier for a CM4 Lite meeting recorder, including changes to power, storage, and the recording peripherals. The published notices use different Creative Commons labels and links. [Upstream README](https://github.com/ShawnHymel/rpi-cm4-base-carrier#license) and [upstream KiCad schematic](https://github.com/ShawnHymel/rpi-cm4-base-carrier/blob/main/hardware/rpi-cm4-base-carrier/rpi-cm4-base-carrier.kicad_sch).
- **SSD1306 OLED CAD.** The symbol and footprint used for Brd1 are based on pforrmi's library and its conversion by v01d.dev. The bundled conversion declares CC BY-NC-SA 4.0. [Original library](https://github.com/pforrmi/KiCad-SSD1306-128x64) and [bundled license notice](meeting_notes-kicad/hardware/libraries/kicad-ssd1306-oled-library/LICENSE). Consider chaning the footprint to a different library if you need a more permissive license.
- **TN Deck by sb-ocr.** Credited for the charging circuit. Its published design files are licensed under CC BY-NC-SA 4.0. [TN Deck design files](https://github.com/sb-ocr/tndeck/tree/main/pcbs) and [license](https://github.com/sb-ocr/tndeck/blob/main/LICENSE).

## Component libraries and 3D models

- The CM4IO footprint and Hirose DF40C-100DS model come from the Raspberry Pi CM4 IO Board design files. Raspberry Pi publishes separate terms for design files and third-party STEP models. Redistribution rights for the bundled Hirose model are unverified. [CM4IO design files](https://pip.raspberrypi.com/categories/1210-design-files) and [Raspberry Pi design file licensing](https://www.raspberrypi.com/licensing/#design-file-licensing).
- The local Ultra Librarian footprints include the SMBJ5.0A-TR and TPS61235PRWLR. The SMBJ5.0A-TR footprint carries an Accelerated Designs copyright notice. The vendor's published download terms distinguish designs that incorporate models from distribution of the library files themselves. [Ultra Librarian download terms](https://cad.ultralibrarian.com/OrCAD/Home/Part?partUuid=d9f82e9b-1072-11e9-ab3a-0a3560a4cccc).
- The project also references separately installed KiCad standard libraries. Those libraries are provided under CC BY-SA 4.0 with the KiCad library exception. [KiCad library license](https://www.kicad.org/libraries/license/).
- Other bundled vendor STEP models cover the BQ25616 charger, MAX17048 fuel gauge, MSD-4-A card socket, and SPM5020T inductor. Redistribution terms for those copies are unverified.

## Manufacturer documentation

The bundled Raspberry Pi Compute Module 4 datasheet, release 4, is copyright 2022-2026 Raspberry Pi Ltd. The publisher PDF is included unmodified under CC BY-ND 4.0. [Original datasheet](https://pip-assets.raspberrypi.com/categories/634-raspberry-pi-compute-module-4/documents/RP-008168-DS-4-cm4-datasheet.pdf?disposition=inline) and [CC BY-ND 4.0](https://creativecommons.org/licenses/by-nd/4.0/).

The [manufacturer datasheet index](meeting_notes-kicad/datasheets/README.md) lists the publisher links for the other components.
