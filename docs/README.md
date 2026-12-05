# PCB and software overview

## PCB routing

![meeting_notes PCB with front copper in red and back copper in blue](pcb-routing.png)

KiCad plan view with copper pours hidden to highlight tracks, pads, and vias.

## PCB top view

![Top-down 3D render of the meeting_notes carrier](pcb-3d-top.png)

The view uses the [3D models linked in the KiCad project](../meeting_notes-kicad/hardware/libraries/README_AUDIT.md). Parts without a linked model appear as their footprints.

## Software flow

```mermaid
flowchart TD
    Service["systemd starts meeting_note.service"]
    Main["main.py loads .env and starts RecorderFSM"]
    Idle["IDLE · wait for SW1 on GPIO11"]
    Recording["RECORDING · arecord writes a stereo WAV"]
    Processing["PROCESSING · start the background worker"]
    Convert["audio_utils.py · FFmpeg produces a validated 16 kHz mono WAV"]
    Transcript["mistral_wrapper.py · transcribe with speaker labels, then save the transcript"]
    Report["mistral_wrapper.py · generate and save English minutes"]
    Email["gmail_sender.py · send the minutes through Gmail SMTP"]
    Error["ERROR · log the cause and keep available files"]

    Service --> Main --> Idle
    Idle -->|"SW1 · start capture"| Recording
    Recording -->|"SW1 · stop and validate capture"| Processing
    Processing --> Convert --> Transcript --> Report --> Email
    Email -->|"Processing complete"| Idle
    Idle -->|"Capture start fails"| Error
    Recording -->|"Capture or stop fails"| Error
    Processing -.->|"Worker reports a failure"| Error
    Error -->|"SW1 · dismiss the error"| Idle
```

- [`setup.sh`](../meeting_notes-software/setup.sh) installs dependencies and uses [`configure_cm4.py`](../meeting_notes-software/configure_cm4.py) to configure the I²S overlay and render the [`meeting_note.service`](../meeting_notes-software/meeting_note.service) template.
- [`main.py`](../meeting_notes-software/main.py) handles queued button and worker events. Its background tasks use [`battery_utils.py`](../meeting_notes-software/battery_utils.py) to read the optional MAX17048 and [`screen_utils.py`](../meeting_notes-software/screen_utils.py) to show the current state on the optional OLED.
- [`audio_utils.py`](../meeting_notes-software/audio_utils.py) selects the microphone's left channel. The worker keeps the mono WAV, transcript, and report as each becomes available. The hardware check and recording test run locally.
