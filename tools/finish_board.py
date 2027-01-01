#!/usr/bin/env python3
"""Route the placed board, pour ground, and fill zones."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pcbnew

ROOT = Path("/agent/repos/xlr-mute-switch/hardware")
BOARD = ROOT / "xlr-mute-switch.kicad_pcb"
DSN = Path("/tmp/xlr-mute.dsn")
SES = Path("/tmp/xlr-mute.ses")
FREEROUTING = Path("/tmp/fr.jar")


def mm(value: float) -> int:
    return pcbnew.FromMM(value)


def add_zone(board: pcbnew.BOARD, layer: int, net: pcbnew.NETINFO_ITEM, width: float, height: float) -> None:
    zone = pcbnew.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(net)
    zone.SetLocalClearance(mm(0.25))
    zone.SetMinThickness(mm(0.2))
    zone.SetThermalReliefGap(mm(0.3))
    zone.SetThermalReliefSpokeWidth(mm(0.4))
    zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    outline = zone.Outline()
    outline.NewOutline()
    for x, y in ((0.6, 0.6), (width - 0.6, 0.6), (width - 0.6, height - 0.6), (0.6, height - 0.6)):
        outline.Append(mm(x), mm(y))
    zone.SetIsFilled(False)
    board.Add(zone)


def main() -> None:
    board = pcbnew.LoadBoard(str(BOARD))
    if not pcbnew.ExportSpecctraDSN(board, str(DSN)):
        raise RuntimeError("DSN export failed")
    if SES.exists():
        SES.unlink()
    subprocess.check_call([
        "xvfb-run", "-a", "java", "-jar", str(FREEROUTING),
        "-de", str(DSN),
        "-do", str(SES),
        "-mp", "8",
        "-mt", "1",
    ], timeout=600)
    if not SES.exists():
        raise RuntimeError("Freerouting did not write a SES file")
    board = pcbnew.LoadBoard(str(BOARD))
    imported = (
        pcbnew.ImportSpecctraSES(board, str(SES))
        if pcbnew.ImportSpecctraSES.__doc__ and "BOARD" in (pcbnew.ImportSpecctraSES.__doc__ or "")
        else pcbnew.ImportSpecctraSES(str(SES))
    )
    if not imported:
        raise RuntimeError("SES import failed")
    # SW1 pad 3 is a PTH ground pad near the top edge. A via ties the back pour to the front ground track.
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(115.4), pcbnew.FromMM(13.0)))
    via.SetWidth(pcbnew.FromMM(0.6))
    via.SetDrill(pcbnew.FromMM(0.3))
    via.SetNet(board.FindNet("GND"))
    board.Add(via)

    box = board.GetBoardEdgesBoundingBox()
    width = box.GetWidth() / 1e6
    height = box.GetHeight() / 1e6
    gnd = board.FindNet("GND")
    add_zone(board, pcbnew.F_Cu, gnd, width, height)
    add_zone(board, pcbnew.B_Cu, gnd, width, height)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    pcbnew.SaveBoard(str(BOARD), board)
    print(f"routed and poured {BOARD}")


if __name__ == "__main__":
    main()
