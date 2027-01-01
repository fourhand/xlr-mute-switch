#!/usr/bin/env python3
"""Export JLCPCB fabrication files from the routed board."""

from __future__ import annotations

import csv
import subprocess
import zipfile
from pathlib import Path

import pcbnew

ROOT = Path("/agent/repos/xlr-mute-switch")
BOARD = ROOT / "hardware" / "xlr-mute-switch.kicad_pcb"
SCH = ROOT / "hardware" / "xlr-mute-switch.kicad_sch"
FAB = ROOT / "hardware" / "fab"
GERBER = FAB / "gerber"

THT = {"J1", "J2", "J3", "J4", "SW1", "C1", "C2", "C10", "C11", "H1", "H2", "H3", "H4"}


def run(cmd: list[str]) -> None:
    subprocess.check_call(cmd)


def main() -> None:
    GERBER.mkdir(parents=True, exist_ok=True)
    run([
        "kicad-cli", "pcb", "export", "gerbers",
        "-o", str(GERBER) + "/",
        "--layers", "F.Cu,B.Cu,F.Paste,B.Paste,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts",
        str(BOARD),
    ])
    run([
        "kicad-cli", "pcb", "export", "drill",
        "-o", str(GERBER) + "/",
        "--format", "excellon",
        "--excellon-units", "mm",
        "--generate-map",
        str(BOARD),
    ])
    zip_path = FAB / "xlr-mute-switch-gerber.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(GERBER.iterdir()):
            if path.is_file():
                zf.write(path, path.name)

    board = pcbnew.LoadBoard(str(BOARD))
    bom_rows: dict[tuple[str, str, str], list[str]] = {}
    cpl_rows = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref.startswith("H") or ref in THT:
            continue
        value = fp.GetValue()
        footprint = fp.GetFPID().GetUniStringLibId()
        try:
            if hasattr(fp, "GetFieldText"):
                lcsc = fp.GetFieldText("LCSC")
            elif hasattr(fp, "HasProperty") and fp.HasProperty("LCSC"):
                lcsc = fp.GetProperty("LCSC")
            else:
                lcsc = ""
        except Exception:
            lcsc = ""
        key = (value, footprint, lcsc)
        bom_rows.setdefault(key, []).append(ref)
        if ref in THT:
            continue
        pos = fp.GetPosition()
        cpl_rows.append({
            "Designator": ref,
            "Mid X": f"{pos.x / 1e6:.4f}",
            "Mid Y": f"{-pos.y / 1e6:.4f}",
            "Layer": "Top",
            "Rotation": f"{fp.GetOrientationDegrees():.1f}",
        })

    with (FAB / "bom.csv").open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (value, footprint, lcsc), refs in sorted(bom_rows.items(), key=lambda item: item[1][0]):
            writer.writerow([value, ",".join(sorted(refs)), footprint, lcsc])

    with (FAB / "cpl.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        writer.writeheader()
        writer.writerows(sorted(cpl_rows, key=lambda row: row["Designator"]))

    run(["kicad-cli", "sch", "export", "pdf", "-o", str(FAB / "schematic.pdf"), str(SCH)])
    run([
        "kicad-cli", "pcb", "export", "pdf",
        "-o", str(FAB / "board.pdf"),
        "--layers", "F.Cu,B.Cu,F.SilkS,F.Fab,Edge.Cuts",
        str(BOARD),
    ])
    print(f"wrote {FAB}")


if __name__ == "__main__":
    main()
