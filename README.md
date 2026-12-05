# CM4 Meeting Notes Recorder

This repository contains the [KiCad carrier board](meeting_notes-kicad/README.md) and the [software](meeting_notes-software/README.md) for a meeting notes recorder.

The recorder is built around a Raspberry Pi Compute Module 4 Lite (**Wi-Fi**) mounted on a carrier board that integrates a microphone, an OLED display, a record button, and a rechargeable battery into a pocket-sized design.

TLDR; flash the SD card, git clone and install the software. Turn on the board using S1 switch. When you see a cat on the display, press SW1 to start recording, when done, click again to start the transcription/report generation and email delivery.

Yes, the CM4 is overkill for this project, but the CM0 is nowhere to be found.

<p align="center"><img src="docs/card-on.png" width="80%" alt="The card on, on battery"></p>

# HUGE DISCLAIMERS

* This project is my first **ever** PCB design. It is not a production-ready design. It worked for me :') from what i've seen, use it at your own risk! That being said, I hope it can be useful to someone else.


* The software is 80% vibecoded and not optimized. Its main purpose is to demonstrate the hardware capabilities. Yes Mistral model names are hardcoded, prompts are not optimized and it could be rewritten in Rust.

* I think I broke the microphone by trying to resolder the screen, and I completely forgot there's a hole for the microphone on the carrier, so some flux residue is probably blocking it now ¯\_(ツ)_/¯ (shit happens).

Nonetheless, any feedback, suggestions, improvements, and contributions are always welcome!

# Project structure

```text
public_meeting_notes/
├── docs/                              PCB views and software flow
├── meeting_notes-kicad/               Hardware project (Kicad 9)
│   ├── hardware/
│   │   ├── rpi-cm4-base-carrier/      PCB and schematics
│   │   └── libraries/                 Symbols, footprints, and 3D models
│   ├── manufacturing/                 Gerbers, BOMs, placements, and drawings
│   ├── datasheets/                    Manufacturer datasheets (PDF)
│   └── audit/baseline/                Reference netlist
└── meeting_notes-software/            Application installed on the CM4 (python >3.11 & uv)
    ├── main.py                        Application entry point and diagnostics
    ├── setup.sh                       meeting_note setup script
    ├── .env.example                   Local configuration template
    └── tests/                         Tests that run without the hardware
```

The Python modules handle audio recording, display, battery gauge, transcription, and email delivery.

<p align="center"><img src="docs/pcb-routing.png" width="48%" alt="Routing"> <img src="docs/pcb-3d-top.png" width="48%" alt="3D PCB View"></p>

# How to use
## 1. Prepare the microSD card

In Raspberry Pi Imager, select Raspberry Pi **4** and **Raspberry Pi OS Lite (64-bit)**. Before writing the image, set the hostname, create the user account, configure Wi-Fi, and enable SSH. Insert the microSD card in the carrier and start the CM4 board (S1 Switch). The CM4 needs internet access to install dependencies.

## 2. Copy and install the software

Connect to the CM4 over SSH and clone this repository. Go to the **meeting_notes-software** subdirectory and run the installer. 

The installer creates a Python virtual environment, installs the dependencies, and configures the systemd service. Everything is done through `setup.sh`.


Remember to fill the `.env` file on the same directory with:

| Variable | Value |
| --- | --- |
| `MISTRAL_API_KEY` | Mistral API key for transcription and report generation |
| `GMAIL_SENDER` | Gmail address of the sending account |
| `GMAIL_TOKEN` | Gmail app password for the sending account |
| `REPORT_RECIPIENTS` | One recipient or a comma-separated list of email addresses |

Reboot to load the audio driver and start the service.

_If i2c-1 is missing after reboot, run sudo raspi-config and select Interface Options → I2C → Yes._ Or _sudo raspi-config nonint do_i2c 0_ 

You can check the logs after reboot to see if everything is working currectly. Run:

```sh
sudo journalctl -u meeting_note.service -f
```

Press **SW1** to start recording. Press it again to stop recording and start transcription, English report generation, and email delivery. By default, the files are stored in `~/meeting_notes-software/recordings/`.


# Acknowledgement

* [CM 4 carrier](https://github.com/ShawnHymel/rpi-cm4-base-carrier)
* [Charging circuit](https://github.com/sb-ocr/tndeck)

## Licenses

- The Python application is available under the [MIT License](meeting_notes-software/LICENSE).
- The project's KiCad design files and modifications are available under the [Creative Commons Attribution-ShareAlike 4.0 International License](meeting_notes-kicad/LICENSE).

The carrier board is based on Shawn Hymel's Raspberry Pi CM4 Base Carrier. Bundled third-party footprints, 3D models, and datasheets are subject to their own terms. [Upstream carrier design](https://github.com/ShawnHymel/rpi-cm4-base-carrier)
