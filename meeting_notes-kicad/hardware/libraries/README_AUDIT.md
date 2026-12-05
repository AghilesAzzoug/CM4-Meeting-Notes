# KiCad libraries

The project declares 48 symbols in `meeting_notes.kicad_sym` and 11 footprints across nine local libraries. The remaining footprints come from the KiCad 9 standard libraries. The project tables `sym-lib-table` and `fp-lib-table` use `${KIPRJMOD}/../libraries/` for local paths.

## 3D models

Both `Module1` placements use the same Hirose DF40C-100DS STEP model from the [Raspberry Pi CM4IO design files](https://pip.raspberrypi.com/categories/1210-design-files). Four additional local models cover the J3 microSD slot, L2 inductor, U2 gauge, and U4 charger. Other referenced models come from the KiCad 9 standard 3D library.

J1, J2, L1, S1, the test points, and some other components have footprints and mechanical outlines in the PCB. The 3D export omits these parts. The former J1, J2, and test-point references did not resolve in the standard 9.0.7 library. Use the manufacturer drawings for enclosure clearances around the HRO USB-C connector, the TDK SPM6530T inductor, and the C&K JS102011SCQN switch travel. The CM4 module and display are fitted separately.

With the standard models installed, export the board from `meeting_notes-kicad/`.

```sh
kicad-cli pcb export step --output meeting_notes.step hardware/rpi-cm4-base-carrier/rpi-cm4-meeting_notes.kicad_pcb
```
