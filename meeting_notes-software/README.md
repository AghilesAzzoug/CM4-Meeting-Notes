# Meeting notes Software

This application runs on the [CM4 Lite Wi-Fi meeting notes carrier](../meeting_notes-kicad/README.md).

When idle, the application waits for a recording to start. A cat walks across the OLED display while it's waiting.

Press **SW1** to start recording audio. A timer and recording indicator appear on the display. Press **SW1** again to stop recording and send the audio to the Mistral API for transcription and meeting notes generation. The notes are then emailed to the configured recipients using Gmail.

By default, the application stores audio recordings, transcripts, and generated reports in the `recordings/` directory.

If something goes wrong, check the service log to find out what happened. Press **SW1** to dismiss the error message on the display.


## Supported hardware

The connections below come from the board netlist. GPIO numbers follow BCM numbering.

| Function | Hardware and connection |
| --- | --- |
| SW1 button | Active-low GPIO11, with the external 10 kΩ pull-up R15 to 3.3 V |
| MK1 microphone | ICS-43434 with SCK on GPIO18, WS on GPIO19, SD on GPIO20, and LR tied to GND for the left channel |
| U2 fuel gauge | MAX17048 on I²C-1 at address 0x36, with voltage and ModelGauge state of charge |
| Brd1 display | Four-pin Joy-IT SBC-OLED01, SSD1306 128 × 64 on I²C-1 at address 0x3C |
| I²C bus | GPIO2 for SDA and GPIO3 for SCL, shared by the display and gauge |
| U4 charger | Standalone BQ25616RTWR configured in hardware |

The MAX17048 replaces the earlier INA219 integration. The display reads the battery percentage from the gauge's state-of-charge register. The MAX17048 measures cell voltage and state of charge. If the gauge stops responding, the display shows `?` and the log records the error.

The battery and display are optional. The application can run on the board's dedicated 5 V / 3 A USB-C supply with the gauge, the display, or the I²C bus unavailable. Recording, transcription, and email delivery remain available. Use `journalctl` over SSH to read errors. Restart the service after connecting a display to initialize it.

The microphone uses the `googlevoicehat-soundcard` overlay. ALSA captures **48 kHz stereo S32_LE** and FFmpeg selects the **left channel** before writing a 16 kHz mono PCM 16-bit WAV. The application and `--record-test` apply **+12 dB** of gain by default, followed by a limiter at 95 percent of full scale. Set `AUDIO_GAIN_DB` in `.env` from `0` to `40`. A value of `0` preserves the original mono level. The raw stereo capture retains its original level. Gain also increases noise, so check the microphone placement when adjusting it.

S1 cuts power at the hardware level. Shut down Linux before using it to protect the microSD card. SW1 controls recording. The circuit handles GPIO10/BAT_ALERT and the hardware LEDs directly.

## Install on the CM4

Use **64-bit Raspberry Pi OS Lite**, system Python 3.11 through 3.14, and Wi-Fi with SSH access. The USB-C port supplies power. Follow the [installation guide at the project root](../README.md) to prepare the microSD card and transfer this directory.

From `meeting_notes-software/` on the CM4, run the installer as the user who will run the service.

```sh
bash setup.sh
nano .env
sudo reboot
```

The installer checks for a Raspberry Pi Compute Module 4 and uses `sudo` for system steps. It installs ALSA, FFmpeg, and I²C tools, synchronizes the Python dependencies with `uv.lock`, and enables the systemd service for the next boot. It uses the installation directory and current user to render the service unit. It backs up `config.txt` before editing the boot settings.

The installer adds this managed block to `/boot/firmware/config.txt`, or to `/boot/config.txt` on an older image.

```ini
[all]
dtparam=i2c_arm=on
dtparam=spi=off
dtoverlay=googlevoicehat-soundcard
```

GPIO11 is also the SPI clock pin, so the installer disables SPI to free it for SW1. The installer reports incompatible audio overlays for review. It preserves unrelated settings such as the CM4 Wi-Fi antenna selection and leaves `/etc/asound.conf` alone. VoiceHAT also uses GPIO16 for its amplifier, which is available on this carrier.

Set `MISTRAL_API_KEY`, `GMAIL_SENDER`, `GMAIL_TOKEN` (a Gmail app password), and `REPORT_RECIPIENTS` in `.env`. Enter multiple recipients as a comma-separated list. The local diagnostics can run without email settings.

You can also configure `AUDIO_DEVICE`, `AUDIO_GAIN_DB`, `I2C_BUS`, `BATTERY_I2C_ADDRESS`, `OLED_I2C_ADDRESS`, `OLED_DRIVER`, and `RECORDINGS_DIR`. Relative recording paths resolve from the application directory. Select `sh1106` only for a display with that controller. The specified four-pin SBC-OLED01 uses `ssd1306`.

## Verify the device

After rebooting, stop the service to free GPIO11 and the microphone.

```sh
sudo systemctl stop meeting_note.service
arecord -l
.venv/bin/python main.py --check-hardware
.venv/bin/python main.py --record-test 5
```

`--check-hardware` tries the battery gauge and display, then reads SW1 and checks one second of capture in the required format. Missing optional peripherals do not prevent the audio check. The gauge needs a connected, powered battery to respond. These diagnostics run locally and leave transcription and email to the normal service.

If `arecord -l` reports a card other than `sndrpigooglevoi`, set `AUDIO_DEVICE=hw:CARD=<identifier>,DEV=0` in `.env` using the actual card identifier.

If `arecord -l` reports no capture card, verify that `dtoverlay=googlevoicehat-soundcard` is in the boot configuration actually used by the device, then reboot the CM4 to reload the overlay. If the card is still missing, collect the following information over SSH.

```sh
uname -r
cat /proc/asound/cards
grep -nE '^\[|^[[:space:]]*(dtoverlay|dtparam|include)' /boot/firmware/config.txt
ls -l /boot/firmware/overlays/googlevoicehat-soundcard.dtbo
sudo dmesg | grep -Ei 'voicehat|bcm.*i2s|snd|asoc|defer|gpio.*16'
```

Use the `/boot` paths on older images. An empty ALSA list indicates that the OS did not register a capture device. If a card is present but capture fails, the service preserves the original ALSA error and logs each attempted capture in `recordings/*_stereo.arecord.log`.

`--record-test 5` prints the path of a five-second mono WAV and keeps the raw stereo file for diagnosis. Transfer the WAV to a computer to listen for intelligibility and clipping. The carrier has no audio output.

```sh
sudo systemctl start meeting_note.service
sudo journalctl -u meeting_note.service -f
```

Press SW1 twice to verify recording, the elapsed time and battery display when connected, the WAV, the `.transcript.txt` and `.report.md` files, and email delivery. A transcription or email failure preserves files already produced. When the service stops, it sends SIGINT to `arecord` so it can finalize the WAV without starting transcription.

## Run the tests without hardware

```sh
uv sync --frozen
.venv/bin/python -m unittest discover -s tests -v
```

Install FFmpeg for the audio tests. The suite uses a simulated I²C bus and GPIO backend. It checks the MAX17048 byte order and fractional state of charge, SW1 polarity, FFmpeg left-channel selection, capture errors, and local file retention on network failure. The tests mock Mistral and Gmail. Physical checks still cover microphone, Wi-Fi, display, and battery behavior on the CM4.
