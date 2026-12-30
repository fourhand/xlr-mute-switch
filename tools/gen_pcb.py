#!/usr/bin/env python3
"""Place the XLR mute board, assign nets, and leave routing to Freerouting."""

from __future__ import annotations

import re
from pathlib import Path

import pcbnew

ROOT = Path("/agent/repos/xlr-mute-switch/hardware")
NETLIST = Path("/tmp/sch.net")
FP_ROOT = Path("/usr/share/kicad/footprints")

BOARD_W = 176.0
BOARD_H = 118.0

# ref: (footprint, x, y, rotation_deg)
# Connector noses face the board edge: female XLR left, male XLR right,
# footswitch and DC jack on the bottom edge.
PLACEMENT = {
    "J1": ("Connector_Audio:Jack_XLR_Neutrik_NC3FAH_Horizontal", 19.2, 36.0, 180),
    "J2": ("Connector_Audio:Jack_XLR_Neutrik_NC3MAH_Horizontal", 152.6, 40.0, 90),
    "J3": ("Connector_Audio:Jack_6.35mm_Neutrik_NMJ6HCD2_Horizontal", 32.0, 97.4, 0),
    "J4": ("Connector_BarrelJack:BarrelJack_Horizontal", 78.0, 102.8, 90),
    "SW1": ("Button_Switch_THT:SW_Slide_SPDT_Straight_CK_OS102011MS2Q", 118.0, 10.0, 0),
    "C1": ("Capacitor_THT:CP_Radial_D10.0mm_P5.00mm", 42.0, 22.0, 0),
    "C2": ("Capacitor_THT:CP_Radial_D10.0mm_P5.00mm", 42.0, 40.0, 0),
    "U1": ("Package_SO:SO-4_4.4x4.3mm_P2.54mm", 68.0, 24.0, 0),
    "R1": ("Resistor_SMD:R_0603_1608Metric", 68.0, 32.0, 0),
    "D1": ("Diode_SMD:D_SOD-123", 40.0, 56.0, 0),
    "D2": ("Diode_SMD:D_SOD-123", 52.0, 56.0, 0),
    "D3": ("Diode_SMD:D_SOD-123", 64.0, 56.0, 0),
    "D4": ("Diode_SMD:D_SOD-123", 76.0, 56.0, 0),
    "R2": ("Resistor_SMD:R_0603_1608Metric", 40.0, 64.0, 90),
    "R3": ("Resistor_SMD:R_0603_1608Metric", 52.0, 64.0, 90),
    "R4": ("Resistor_SMD:R_0603_1608Metric", 64.0, 64.0, 90),
    "R5": ("Resistor_SMD:R_0603_1608Metric", 84.0, 48.0, 90),
    "R6": ("Resistor_SMD:R_0603_1608Metric", 90.0, 56.0, 0),
    "D5": ("Package_TO_SOT_SMD:SOT-23", 102.0, 56.0, 0),
    "Q1": ("Package_TO_SOT_SMD:SOT-23", 114.0, 56.0, 0),
    "D6": ("Diode_SMD:D_SOD-123", 126.0, 52.0, 0),
    "R7": ("Resistor_SMD:R_0603_1608Metric", 126.0, 60.0, 0),
    "R8": ("Resistor_SMD:R_0603_1608Metric", 100.0, 62.0, 0),
    "D7": ("Diode_SMD:D_SMA", 78.0, 86.0, 90),
    "D8": ("Package_TO_SOT_SMD:SOT-23", 94.0, 78.0, 0),
    "C3": ("Capacitor_SMD:C_0805_2012Metric", 106.0, 78.0, 0),
    "U2": ("Package_TO_SOT_SMD:SOT-23", 118.0, 78.0, 0),
    "C4": ("Capacitor_SMD:C_0805_2012Metric", 130.0, 78.0, 0),
    "C5": ("Capacitor_SMD:C_0603_1608Metric", 140.0, 78.0, 0),
    "R9": ("Resistor_SMD:R_0603_1608Metric", 40.0, 74.0, 0),
    "R10": ("Resistor_SMD:R_0603_1608Metric", 52.0, 74.0, 0),
    "C6": ("Capacitor_SMD:C_0603_1608Metric", 62.0, 74.0, 0),
    "R11": ("Resistor_SMD:R_0603_1608Metric", 108.0, 18.0, 0),
    "U3": ("Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", 78.0, 68.0, 0),
    "C7": ("Capacitor_SMD:C_0603_1608Metric", 92.0, 68.0, 90),
    "U4": ("Package_SO:SOIC-14_3.9x8.7mm_P1.27mm", 112.0, 68.0, 0),
    "C8": ("Capacitor_SMD:C_0603_1608Metric", 126.0, 68.0, 90),
    "R12": ("Resistor_SMD:R_0603_1608Metric", 138.0, 52.0, 0),
    "C9": ("Capacitor_SMD:C_0603_1608Metric", 148.0, 52.0, 0),
    "R13": ("Resistor_SMD:R_0603_1608Metric", 138.0, 60.0, 0),
    "Q2": ("Package_TO_SOT_SMD:SOT-23", 150.0, 60.0, 0),
    "R14": ("Resistor_SMD:R_0603_1608Metric", 150.0, 68.0, 0),
    "R15": ("Resistor_SMD:R_0603_1608Metric", 138.0, 86.0, 0),
    "D9": ("LED_SMD:LED_0603_1608Metric", 148.0, 86.0, 0),
    "R16": ("Resistor_SMD:R_0603_1608Metric", 138.0, 94.0, 0),
    "D10": ("LED_SMD:LED_0603_1608Metric", 148.0, 94.0, 0),
}

SILK = [
    ("XLR IN", 6.0, 8.0, 1.6),
    ("XLR OUT", 148.0, 8.0, 1.6),
    ("1 SHIELD  2 HOT  3 COLD", 48.0, 8.0, 1.2),
    ("FOOT SW", 22.0, 78.0, 1.3),
    ("DC 9-12V", 70.0, 92.0, 1.3),
    ("HOLD-PASS", 96.0, 16.5, 1.1),
    ("HOLD-MUTE", 124.0, 16.5, 1.1),
    ("PWR", 156.0, 86.0, 1.0),
    ("MUTE", 156.0, 94.0, 1.0),
    ("C1 C2 2200uF", 34.0, 50.0, 1.0),
    ("XLR MUTE REV A", 100.0, 112.0, 1.4),
]


def mm(x: float) -> int:
    return pcbnew.FromMM(x)


def parse_netlist(path: Path) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    text = path.read_text()
    footprints = {}
    for m in re.finditer(
        r'\(comp \(ref "([^"]+)"\)[\s\S]*?\(footprint "([^"]*)"\)',
        text,
    ):
        footprints[m.group(1)] = m.group(2)
    pads: dict[tuple[str, str], str] = {}
    for m in re.finditer(
        r'\(net \(code "?\d+"?\) \(name "([^"]+)"\)([\s\S]*?)(?=\n    \(net |\n  \)\n)',
        text,
    ):
        net = m.group(1)
        if net.startswith("unconnected-"):
            continue
        for ref, pin in re.findall(r'\(node \(ref "([^"]+)"\) \(pin "([^"]+)"\)', m.group(2)):
            pads[(ref, pin)] = net
    # TRS jack used as a TS footswitch jack: normal contacts follow the switched contacts.
    pads[("J3", "TN")] = pads[("J3", "T")]
    pads[("J3", "RN")] = "GND"
    pads[("J3", "SN")] = "GND"
    return footprints, pads


def load_fp(fp_id: str) -> pcbnew.FOOTPRINT:
    lib, name = fp_id.split(":")
    fp = pcbnew.FootprintLoad(str(FP_ROOT / f"{lib}.pretty"), name)
    if fp is None:
        raise RuntimeError(f"missing footprint {fp_id}")
    return fp


def add_outline(board: pcbnew.BOARD) -> None:
    pts = [(0, 0), (BOARD_W, 0), (BOARD_W, BOARD_H), (0, BOARD_H), (0, 0)]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetStart(pcbnew.VECTOR2I(mm(x1), mm(y1)))
        seg.SetEnd(pcbnew.VECTOR2I(mm(x2), mm(y2)))
        seg.SetWidth(mm(0.1))
        board.Add(seg)


def add_silk(board: pcbnew.BOARD) -> None:
    for text, x, y, size in SILK:
        item = pcbnew.PCB_TEXT(board)
        item.SetText(text)
        item.SetLayer(pcbnew.F_SilkS)
        item.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
        item.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
        item.SetTextThickness(mm(0.15))
        board.Add(item)


def add_hole(board: pcbnew.BOARD, ref: str, x: float, y: float) -> None:
    fp = load_fp("MountingHole:MountingHole_3.2mm_M3")
    fp.SetReference(ref)
    fp.SetValue("M3")
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    fp.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
    board.Add(fp)


def courtyard_box(fp: pcbnew.FOOTPRINT) -> tuple[float, float, float, float]:
    box = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
    if box.GetWidth() <= 0:
        box = fp.GetBoundingBox()
    return (
        box.GetLeft() / 1e6,
        box.GetTop() / 1e6,
        box.GetRight() / 1e6,
        box.GetBottom() / 1e6,
    )


def check_placement(board: pcbnew.BOARD) -> None:
    boxes = []
    for fp in board.GetFootprints():
        if fp.GetReference().startswith("H"):
            pos = fp.GetPosition()
            boxes.append((fp.GetReference(), pos.x / 1e6 - 3.6, pos.y / 1e6 - 3.6, pos.x / 1e6 + 3.6, pos.y / 1e6 + 3.6))
            continue
        boxes.append((fp.GetReference(), *courtyard_box(fp)))
    problems = []
    for ref, x0, y0, x1, y1 in boxes:
        if x0 < 0.3 or y0 < 0.3 or x1 > BOARD_W - 0.3 or y1 > BOARD_H - 0.3:
            problems.append(f"{ref} outside board: {x0:.2f},{y0:.2f} .. {x1:.2f},{y1:.2f}")
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            if a[1] < b[3] and a[3] > b[1] and a[2] < b[4] and a[4] > b[2]:
                problems.append(f"overlap {a[0]} {b[0]}")
    if problems:
        raise RuntimeError("placement:\n" + "\n".join(problems))


def build() -> pcbnew.BOARD:
    footprints, pad_nets = parse_netlist(NETLIST)
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    settings = board.GetDesignSettings()
    settings.m_TrackMinWidth = mm(0.2)
    settings.m_MinClearance = mm(0.2)
    settings.m_ViasMinSize = mm(0.6)
    settings.m_ViasMinDrill = mm(0.3)
    settings.m_CopperEdgeClearance = mm(0.3)
    settings.m_HoleClearance = mm(0.25)

    netinfo = {}
    for net in sorted(set(pad_nets.values())):
        item = pcbnew.NETINFO_ITEM(board, net)
        board.Add(item)
        netinfo[net] = item

    default = board.GetAllNetClasses()["Default"]
    default.SetClearance(mm(0.2))
    default.SetTrackWidth(mm(0.25))
    default.SetViaDiameter(mm(0.6))
    default.SetViaDrill(mm(0.3))

    for ref, (fp_id, x, y, rot) in PLACEMENT.items():
        expected = footprints.get(ref)
        if expected and expected != fp_id:
            raise RuntimeError(f"{ref} footprint mismatch: {expected} vs {fp_id}")
        fp = load_fp(fp_id)
        fp.SetReference(ref)
        fp.Reference().SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
        fp.Value().SetVisible(False)
        fp.SetPosition(pcbnew.VECTOR2I(mm(x), mm(y)))
        fp.SetOrientationDegrees(rot)
        board.Add(fp)
        for pad in fp.Pads():
            net = pad_nets.get((ref, pad.GetNumber()))
            if net:
                pad.SetNet(netinfo[net])

    for ref, x, y in (
        ("H1", 6.0, 6.0),
        ("H2", BOARD_W - 6.0, 6.0),
        ("H3", 6.0, BOARD_H - 6.0),
        ("H4", BOARD_W - 6.0, BOARD_H - 6.0),
    ):
        add_hole(board, ref, x, y)

    add_outline(board)
    add_silk(board)
    check_placement(board)
    return board


if __name__ == "__main__":
    board = build()
    out = ROOT / "xlr-mute-switch.kicad_pcb"
    pcbnew.SaveBoard(str(out), board)
    print(f"saved {out}")
