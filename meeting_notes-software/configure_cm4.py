"""Prepare Raspberry Pi boot configuration and render the systemd unit."""
import argparse
from datetime import datetime
from pathlib import Path
import re
import shutil

BEGIN = "# BEGIN meeting_notes-software CM4"
END = "# END meeting_notes-software CM4"
MANAGED_MARKER = re.compile(r"^# (BEGIN|END) ((?:meeting_notes-software|adrian-jpp) CM4(?: A[0-9]+)?)$", re.M)
SETTINGS = "[all]\ndtparam=i2c_arm=on\ndtparam=spi=off\ndtoverlay=googlevoicehat-soundcard\n"
BLOCK = f"{BEGIN}\n{SETTINGS}{END}\n"
LEGACY_INSTALLER_BLOCK = re.compile(
    r"^# BEGIN (?P<name>[a-z]+-software CM4(?: A[0-9]+)?)\n"
    + re.escape(SETTINGS)
    + r"# END (?P=name)$\n?",
    re.M,
)


def boot_config(text):
    text = LEGACY_INSTALLER_BLOCK.sub("", text)
    markers = list(MANAGED_MARKER.finditer(text))
    if len(markers) % 2:
        raise ValueError("Malformed managed CM4 configuration block")
    pairs = list(zip(markers[::2], markers[1::2]))
    seen = set()
    for begin, end in reversed(pairs):
        name = begin[2]
        if begin[1] != "BEGIN" or end.groups() != ("END", name) or name in seen:
            raise ValueError("Malformed managed CM4 configuration block")
        seen.add(name)
        after_end = end.end() + (text[end.end():end.end() + 1] == "\n")
        text = text[:begin.start()] + text[after_end:]
    lines = []
    for line in text.splitlines():
        active = line.split("#", 1)[0].strip()
        if active == "dtoverlay=googlevoicehat-soundcard":
            continue  # Move an existing copy to the single managed block.
        if active.startswith("dtoverlay=") and any(x in active.lower() for x in (
            "hifiberry", "iqaudio", "seeed", "adau7002", "audioinjector", "i2s-mems"
        )):
            raise ValueError(f"Review conflicting audio overlay before setup: {active}")
        lines.append(line)
    return "\n".join(lines).rstrip() + "\n\n" + BLOCK


def render_service(template, project, user):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*\$?", user):
        raise ValueError("Invalid service username")
    path = str(Path(project).resolve())
    if any(c in path for c in '\n\r"\\'):
        raise ValueError("Unsupported characters in project path")
    path = path.replace("%", "%%")  # Literal systemd path, not a specifier.
    return template.replace("@PROJECT_DIR@", path).replace("@SERVICE_USER@", user)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--boot-config", type=Path, required=True)
    parser.add_argument("--service-file", type=Path, required=True)
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--user", required=True)
    args = parser.parse_args()
    old = args.boot_config.read_text()
    updated = boot_config(old)
    if old != updated:
        backup = args.boot_config.with_name(args.boot_config.name + datetime.now().strftime(".meeting_notes-%Y%m%d%H%M%S.bak"))
        shutil.copy2(args.boot_config, backup)
        args.boot_config.write_text(updated)
        print(f"Updated {args.boot_config}; backup: {backup}. Reboot required.")
    else:
        print("Boot configuration already up to date.")
    template = (args.project_dir / "meeting_note.service").read_text()
    args.service_file.write_text(render_service(template, args.project_dir, args.user))


if __name__ == "__main__":
    main()
