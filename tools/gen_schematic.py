#!/usr/bin/env python3
"""Generate the XLR mute-switch KiCad 7 schematic from installed libraries."""

from __future__ import annotations

import math
import re
import uuid
from pathlib import Path

ROOT = Path("/agent/repos/xlr-mute-switch/hardware")
SYM_DIR = Path("/usr/share/kicad/symbols")
PROJECT = "xlr-mute-switch"
SHEET_UUID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1"

LIB_FILES = {
    "Device": "Device.kicad_sym",
    "Diode": "Diode.kicad_sym",
    "Transistor_BJT": "Transistor_BJT.kicad_sym",
    "Transistor_FET": "Transistor_FET.kicad_sym",
    "Regulator_Linear": "Regulator_Linear.kicad_sym",
    "74xx": "74xx.kicad_sym",
    "Connector": "Connector.kicad_sym",
    "Connector_Audio": "Connector_Audio.kicad_sym",
    "Switch": "Switch.kicad_sym",
    "power": "power.kicad_sym",
    "xlr": str(ROOT / "xlr.kicad_sym"),
}


def uid() -> str:
    return str(uuid.uuid4())


def extract_symbol(text: str, name: str) -> str:
    key = f'(symbol "{name}"'
    start = text.find(key)
    if start < 0:
        raise KeyError(name)
    # Walk back to the opening paren of this symbol. key already starts at '('.
    i = start
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                return text[i : j + 1]
    raise RuntimeError(f"unbalanced symbol {name}")


def load_lib(lib: str) -> str:
    path = Path(LIB_FILES[lib])
    if not path.is_absolute():
        path = SYM_DIR / path
    return path.read_text()


_LIB_CACHE: dict[str, str] = {}


def lib_text(lib: str) -> str:
    if lib not in _LIB_CACHE:
        _LIB_CACHE[lib] = load_lib(lib)
    return _LIB_CACHE[lib]


def resolve_symbol(lib: str, name: str) -> tuple[str, str]:
    """Return (definition source name, extends parent or '')."""
    text = lib_text(lib)
    body = extract_symbol(text, name)
    m = re.search(r'\(extends "([^"]+)"\)', body)
    if m:
        return name, m.group(1)
    return name, ""


def _property_map(body: str) -> dict[str, str]:
    props = {}
    for m in re.finditer(r'\(property "([^"]+)" "((?:\\.|[^"\\])*)"', body):
        props[m.group(1)] = m.group(2)
    return props


def flatten_symbol(lib: str, name: str) -> str:
    """Return a self-contained symbol body named lib:name."""
    text = lib_text(lib)
    src_name, parent = resolve_symbol(lib, name)
    child = extract_symbol(text, src_name)
    if not parent:
        return child.replace(f'(symbol "{src_name}"', f'(symbol "{lib}:{src_name}"', 1)
    base = flatten_symbol(lib, parent)
    # Nested unit drawings are named after the parent symbol; KiCad requires the child prefix.
    base = base.replace(f'(symbol "{parent}_', f'(symbol "{src_name}_')
    # Rename the flattened parent to the derived symbol and overlay child properties.
    base = base.replace(f'(symbol "{lib}:{parent}"', f'(symbol "{lib}:{src_name}"', 1)
    child_props = _property_map(child)
    for key, value in child_props.items():
        base = re.sub(
            rf'\(property "{re.escape(key)}" "(?:\\.|[^"\\])*"',
            f'(property "{key}" "{value}"',
            base,
            count=1,
        )
    return base


def embed_symbol(lib: str, name: str) -> str:
    return flatten_symbol(lib, name)


def symbol_pins(lib: str, name: str, unit: int) -> dict[str, tuple[float, float, int]]:
    """Pin number -> (x, y, angle) in symbol coordinates, Y up."""
    text = lib_text(lib)
    src_name, parent = resolve_symbol(lib, name)
    base = parent or src_name
    body = extract_symbol(text, base)
    pins: dict[str, tuple[float, float, int]] = {}
    # Pins may live in unit 0 (shared) or the requested unit.
    for unit_name in (f"{base}_0_0", f"{base}_0_1", f"{base}_{unit}_0", f"{base}_{unit}_1"):
        marker = f'(symbol "{unit_name}"'
        start = body.find(marker)
        if start < 0:
            continue
        nxt = body.find('(symbol "', start + len(marker))
        block = body[start:] if nxt < 0 else body[start:nxt]
        for pm in re.finditer(
            r'\(pin\s+\S+\s+\S+\s+\(at\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\)[\s\S]*?\(number\s+"([^"]+)"',
            block,
        ):
            pins[pm.group(4)] = (float(pm.group(1)), float(pm.group(2)), int(float(pm.group(3))))
    if not pins:
        raise RuntimeError(f"no pins for {lib}:{name} unit {unit}")
    return pins


def rot_point(x: float, y: float, rot: int) -> tuple[float, float]:
    r = math.radians(rot)
    # KiCad symbol rotation is counter-clockwise, schematic Y grows downward,
    # library Y grows upward. Convert library point into sheet offset.
    lx, ly = x, -y
    return (
        lx * math.cos(r) - ly * math.sin(r),
        lx * math.sin(r) + ly * math.cos(r),
    )


class Sch:
    def __init__(self) -> None:
        self.lib_ids: list[tuple[str, str]] = []
        self.parts: list[str] = []
        self.wires: list[str] = []
        self.labels: list[str] = []
        self.texts: list[str] = []
        self.noconnect: list[str] = []
        self.pin_at: dict[tuple[str, int, str], tuple[float, float]] = {}
        self.placed: dict[str, dict] = {}

    def add_lib(self, lib: str, name: str) -> None:
        if (lib, name) not in self.lib_ids:
            self.lib_ids.append((lib, name))

    def place(
        self,
        ref: str,
        lib: str,
        name: str,
        value: str,
        x: float,
        y: float,
        footprint: str,
        nets: dict[str, str],
        unit: int = 1,
        rot: int = 0,
        lcsc: str = "",
        in_bom: bool = True,
        on_board: bool = True,
    ) -> None:
        self.add_lib(lib, name)
        x = round(x / 2.54) * 2.54
        y = round(y / 2.54) * 2.54
        pins = symbol_pins(lib, name, unit)
        pin_uuids = []
        for num in pins:
            pin_uuids.append(f'    (pin "{num}" (uuid {uid()}))')
        props = [
            ("Reference", ref, x, y - 5.08),
            ("Value", value, x, y + 5.08),
            ("Footprint", footprint, x, y),
            ("Datasheet", "", x, y),
        ]
        if lcsc:
            props.append(("LCSC", lcsc, x, y))
        prop_txt = []
        for pname, pval, px, py in props:
            hide = " hide" if pname in ("Footprint", "Datasheet", "LCSC") else ""
            prop_txt.append(
                f'''    (property "{pname}" "{pval}" (at {px:.2f} {py:.2f} 0)
      (effects (font (size 1.27 1.27)){hide})
    )'''
            )
        self.parts.append(
            f'''  (symbol (lib_id "{lib}:{name}") (at {x:.2f} {y:.2f} {rot}) (unit {unit})
    (in_bom {"yes" if in_bom else "no"}) (on_board {"yes" if on_board else "no"}) (dnp no)
    (uuid {uid()})
{chr(10).join(prop_txt)}
{chr(10).join(pin_uuids)}
    (instances
      (project "{PROJECT}"
        (path "/{SHEET_UUID}" (reference "{ref}") (unit {unit}))
      )
    )
  )'''
        )
        self.placed[f"{ref}:{unit}"] = {
            "ref": ref,
            "lib": lib,
            "name": name,
            "x": x,
            "y": y,
            "rot": rot,
            "unit": unit,
            "pins": pins,
        }
        for num in pins:
            self.pin_at[(ref, unit, num)] = self.pin_xy(ref, unit, num)[:2]
        for num, net in nets.items():
            if num not in pins:
                raise KeyError(f"{ref} unit {unit} has no pin {num}; pins={sorted(pins)}")
            self.stub(ref, unit, num, net)

    def pin_xy(self, ref: str, unit: int, num: str) -> tuple[float, float, int]:
        p = self.placed[f"{ref}:{unit}"]
        px, py, ang = p["pins"][num]
        dx, dy = rot_point(px, py, p["rot"])
        # Pin angle is the direction the pin points toward the symbol body, in library space.
        return p["x"] + dx, p["y"] + dy, (ang + p["rot"]) % 360

    def stub(self, ref: str, unit: int, num: str, net: str) -> None:
        x, y, ang = self.pin_xy(ref, unit, num)
        # Outward direction is opposite the pin angle. Library angle 0 means pin points right
        # toward the body, so the connection is approached from the left.
        # After Y flip, recompute outward vector from the transformed pin angle.
        outward = {
            0: (-2.54, 0),
            90: (0, 2.54),
            180: (2.54, 0),
            270: (0, -2.54),
        }[ang]
        # The stored angle is still the library angle. After the Y flip used above,
        # library 90 (pin pointing up, connection below) becomes sheet +Y (down).
        # rot_point already flipped Y, but angle mapping needs the same flip:
        # library angle 0 -> sheet outward left? Let's set the stub from geometry instead.
        # Recreate using library angle and the same transform as the pin.
        lib_ang = self.placed[f"{ref}:{unit}"]["pins"][num][2]
        # Library outward vector (away from body): angle 0 pin is on the left and points right,
        # so outward is left (-1, 0) in library coords.
        lib_out = {
            0: (-1.0, 0.0),
            90: (0.0, -1.0),
            180: (1.0, 0.0),
            270: (0.0, 1.0),
        }[lib_ang]
        ox, oy = rot_point(lib_out[0], lib_out[1], self.placed[f"{ref}:{unit}"]["rot"])
        x2, y2 = x + ox * 1.27, y + oy * 1.27
        self.wires.append(
            f'  (wire (pts (xy {x:.2f} {y:.2f}) (xy {x2:.2f} {y2:.2f})) (stroke (width 0) (type default)) (uuid {uid()}))'
        )
        justify = "left" if ox >= 0 else "right"
        lab_rot = 0 if abs(ox) >= abs(oy) else 90
        self.labels.append(
            f'''  (global_label "{net}" (shape passive) (at {x2:.2f} {y2:.2f} {lab_rot})
    (effects (font (size 1.27 1.27)) (justify {justify}))
    (uuid {uid()})
    (property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {x2:.2f} {y2:.2f} 0)
      (effects (font (size 1.27 1.27)) hide)
    )
  )'''
        )

    def no_connect(self, ref: str, unit: int, num: str) -> None:
        x, y = self.pin_at[(ref, unit, num)]
        self.noconnect.append(f'  (no_connect (at {x:.2f} {y:.2f}) (uuid {uid()}))')

    def text(self, s: str, x: float, y: float, size: float = 1.5) -> None:
        safe = s.replace('"', "'")
        self.texts.append(
            f'  (text "{safe}" (at {x:.2f} {y:.2f} 0) (effects (font (size {size} {size})) (justify left)) (uuid {uid()}))'
        )

    def write(self, path: Path) -> None:
        embedded = []
        seen = set()
        for lib, name in self.lib_ids:
            chunk = embed_symbol(lib, name)
            key = chunk.split("\n", 1)[0]
            if key not in seen:
                seen.add(key)
                embedded.append(chunk)
        lib_block = "\n".join(embedded)
        path.write_text(
            f'''(kicad_sch (version 20230121) (generator eeschema)
  (uuid {SHEET_UUID})
  (paper "A1")
  (title_block
    (title "XLR Mute Switch")
    (date "2027-01-01")
    (rev "D")
    (comment 1 "Balanced shunt mute with AC nulling, phantom pass-through, DC jack powers the board")
  )
  (lib_symbols
{lib_block}
  )
{chr(10).join(self.parts)}
{chr(10).join(self.wires)}
{chr(10).join(self.labels)}
{chr(10).join(self.noconnect)}
{chr(10).join(self.texts)}
)
'''
        )


def build() -> None:
    s = Sch()
    # Blocks are spaced so each crop of the sheet stays readable.
    # Audio path, top left. Pins 2 and 3 stay wired straight through.
    s.place("J1", "Connector_Audio", "NC3FAH", "NC3FAH", 35, 40, "Connector_Audio:Jack_XLR_Neutrik_NC3FAH_Horizontal",
            {"1": "GND", "2": "HOT", "3": "COLD"}, lcsc="")
    s.place("J2", "Connector_Audio", "NC3MAH", "NC3MAH", 85, 40, "Connector_Audio:Jack_XLR_Neutrik_NC3MAH_Horizontal",
            {"1": "GND", "2": "HOT", "3": "COLD", "G": "GND"})

    # Two back-to-back pairs, the pairs in parallel. 22000 uF 63 V each.
    s.place("C1", "Device", "C_Polarized", "22000uF 63V", 30, 80, "Capacitor_THT:CP_Radial_D35.0mm_P10.00mm_SnapIn",
            {"1": "HOT", "2": "CAP_MID"})
    s.place("C2", "Device", "C_Polarized", "22000uF 63V", 60, 80, "Capacitor_THT:CP_Radial_D35.0mm_P10.00mm_SnapIn",
            {"1": "SHUNT", "2": "CAP_MID"})
    s.place("C10", "Device", "C_Polarized", "22000uF 63V", 30, 115, "Capacitor_THT:CP_Radial_D35.0mm_P10.00mm_SnapIn",
            {"1": "HOT", "2": "CAP_MID2"})
    s.place("C11", "Device", "C_Polarized", "22000uF 63V", 60, 115, "Capacitor_THT:CP_Radial_D35.0mm_P10.00mm_SnapIn",
            {"1": "SHUNT", "2": "CAP_MID2"})
    s.place("R1", "Device", "R", "22k", 95, 80, "Resistor_SMD:R_0603_1608Metric",
            {"1": "SHUNT", "2": "COLD"}, lcsc="C31850")
    s.place("U1", "xlr", "GAQY212G2S", "GAQY212G2S", 135, 75, "Package_SO:SO-4_4.4x4.3mm_P2.54mm",
            {"1": "LED_A", "2": "GND", "3": "SHUNT", "4": "COLD"}, lcsc="C7435109")
    s.place("U5", "xlr", "GAQY212G2S", "GAQY212G2S", 135, 110, "Package_SO:SO-4_4.4x4.3mm_P2.54mm",
            {"1": "LED_A2", "2": "GND", "3": "SHUNT", "4": "COLD"}, lcsc="C7435109")

    # DC jack supply only. Pins 2 and 3 stay wired through; the board does not tap phantom.
    # Center-negative, like a guitar pedal. Pin 1 is the center (GND), pin 2 is the sleeve (positive).
    # SS14 conducts only when the sleeve is positive. A center-positive adapter reverse-biases D7.
    s.place("J4", "Connector", "Barrel_Jack", "DC_9-12V", 200, 50, "Connector_BarrelJack:BarrelJack_Horizontal",
            {"1": "GND", "2": "DC_IN"})
    s.place("D7", "Diode", "SS14", "SS14", 240, 50, "Diode_SMD:D_SMA",
            {"2": "DC_IN", "1": "DC_LIM"}, lcsc="C2480")
    s.place("R17", "Device", "R", "82", 275, 50, "Resistor_SMD:R_1206_3216Metric",
            {"1": "DC_LIM", "2": "PRE"}, lcsc="C488989")
    s.place("D8", "Diode", "BZX84Cxx", "BZX84-C13", 310, 50, "Package_TO_SOT_SMD:SOT-23",
            {"3": "PRE", "1": "GND"}, lcsc="C550936")
    s.place("C3", "Device", "C", "10uF", 345, 50, "Capacitor_SMD:C_0805_2012Metric",
            {"1": "PRE", "2": "GND"}, lcsc="C15850")
    s.place("U2", "Regulator_Linear", "MCP1703Ax-500xxTT", "MCP1703T-5002", 385, 50, "Package_TO_SOT_SMD:SOT-23",
            {"1": "GND", "2": "+5V", "3": "PRE"}, lcsc="C50754")
    s.place("C4", "Device", "C", "10uF", 425, 50, "Capacitor_SMD:C_0805_2012Metric",
            {"1": "+5V", "2": "GND"}, lcsc="C15850")
    s.place("C5", "Device", "C", "100nF", 455, 50, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "+5V", "2": "GND"}, lcsc="C14663")

    # Footswitch, mode, and logic, lower left.
    s.place("J3", "Connector_Audio", "AudioJack3", "FOOTSW_1/4_TRS", 35, 175, "Connector_Audio:Jack_6.35mm_Neutrik_NMJ6HCD2_Horizontal",
            {"T": "FSW_TIP", "S": "GND", "R": "GND"})
    s.place("SW1", "Switch", "SW_SPDT", "MODE", 85, 175, "Button_Switch_THT:SW_Slide_SPDT_Straight_CK_OS102011MS2Q",
            {"1": "+5V", "2": "MODE", "3": "GND"})
    s.place("R9", "Device", "R", "10k", 130, 175, "Resistor_SMD:R_0603_1608Metric",
            {"1": "+5V", "2": "FSW_TIP"}, lcsc="C25804")
    s.place("R10", "Device", "R", "10k", 160, 175, "Resistor_SMD:R_0603_1608Metric",
            {"1": "FSW_TIP", "2": "FSW_DB"}, lcsc="C25804")
    s.place("C6", "Device", "C", "100nF", 190, 175, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "FSW_DB", "2": "GND"}, lcsc="C14663")
    s.place("R11", "Device", "R", "100k", 220, 175, "Resistor_SMD:R_0603_1608Metric",
            {"1": "MODE", "2": "GND"}, lcsc="C25803")

    s.place("U3", "74xx", "74HC14", "74HC14D", 35, 220, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"1": "FSW_DB", "2": "PRESSED"}, unit=1, lcsc="C5605")
    s.place("U3", "74xx", "74HC14", "74HC14D", 75, 220, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"3": "MUTE_REQ", "4": "CLAMP"}, unit=2, lcsc="C5605")
    s.place("U3", "74xx", "74HC14", "74HC14D", 110, 220, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"5": "GND"}, unit=3, lcsc="C5605")
    s.place("U3", "74xx", "74HC14", "74HC14D", 145, 220, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"9": "GND"}, unit=4, lcsc="C5605")
    s.place("U3", "74xx", "74HC14", "74HC14D", 180, 220, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"11": "GND"}, unit=5, lcsc="C5605")
    s.place("U3", "74xx", "74HC14", "74HC14D", 215, 220, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"13": "GND"}, unit=6, lcsc="C5605")
    s.place("U3", "74xx", "74HC14", "74HC14D", 255, 220, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"14": "+5V", "7": "GND"}, unit=7, lcsc="C5605")
    s.place("C7", "Device", "C", "100nF", 295, 220, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "+5V", "2": "GND"}, lcsc="C14663")

    s.place("U4", "74xx", "74HC86", "74HC86D", 35, 265, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"1": "MODE", "2": "PRESSED", "3": "MUTE_REQ"}, unit=1, lcsc="C5955")
    s.place("U4", "74xx", "74HC86", "74HC86D", 80, 265, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"4": "GND", "5": "GND"}, unit=2, lcsc="C5955")
    s.place("U4", "74xx", "74HC86", "74HC86D", 120, 265, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"9": "GND", "10": "GND"}, unit=3, lcsc="C5955")
    s.place("U4", "74xx", "74HC86", "74HC86D", 160, 265, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"12": "GND", "13": "GND"}, unit=4, lcsc="C5955")
    s.place("U4", "74xx", "74HC86", "74HC86D", 205, 265, "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm",
            {"14": "+5V", "7": "GND"}, unit=5, lcsc="C5955")
    s.place("C8", "Device", "C", "100nF", 250, 265, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "+5V", "2": "GND"}, lcsc="C14663")

    # Darlington follower keeps the RC ramp unloaded. Each PhotoMOS LED has its own 220 ohm.
    s.place("R12", "Device", "R", "47k", 330, 185, "Resistor_SMD:R_0603_1608Metric",
            {"1": "MUTE_REQ", "2": "RAMP"}, lcsc="C25819")
    s.place("C9", "Device", "C", "1uF", 360, 185, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "RAMP", "2": "GND"}, lcsc="C29936")
    s.place("R13", "Device", "R", "1k", 390, 185, "Resistor_SMD:R_0603_1608Metric",
            {"1": "RAMP", "2": "Q3_B"}, lcsc="C21190")
    s.place("Q3", "Transistor_BJT", "MMBT3904", "MMBT3904", 425, 185, "Package_TO_SOT_SMD:SOT-23",
            {"1": "Q3_B", "2": "Q3_E", "3": "+5V"}, lcsc="C20526")
    s.place("Q2", "Transistor_BJT", "MMBT3904", "MMBT3904", 465, 185, "Package_TO_SOT_SMD:SOT-23",
            {"1": "Q3_E", "2": "LED_DRV", "3": "+5V"}, lcsc="C20526")
    s.place("R14", "Device", "R", "220", 330, 230, "Resistor_SMD:R_0603_1608Metric",
            {"1": "LED_DRV", "2": "LED_A"}, lcsc="C107696")
    s.place("R18", "Device", "R", "220", 365, 230, "Resistor_SMD:R_0603_1608Metric",
            {"1": "LED_DRV", "2": "LED_A2"}, lcsc="C107696")
    s.place("R15", "Device", "R", "1k", 405, 230, "Resistor_SMD:R_0603_1608Metric",
            {"1": "+5V", "2": "PWR_LED"}, lcsc="C21190")
    s.place("D9", "Device", "LED", "GREEN", 440, 230, "LED_SMD:LED_0603_1608Metric",
            {"2": "PWR_LED", "1": "GND"}, lcsc="C12624")
    s.place("R16", "Device", "R", "1k", 475, 230, "Resistor_SMD:R_0603_1608Metric",
            {"1": "MUTE_REQ", "2": "MUTE_LED"}, lcsc="C21190")
    s.place("D10", "Device", "LED", "RED", 510, 230, "LED_SMD:LED_0603_1608Metric",
            {"2": "MUTE_LED", "1": "GND"}, lcsc="C2286")

    s.place("#FLG1", "power", "PWR_FLAG", "PWR_FLAG", 500, 40, "", {"1": "GND"}, in_bom=False, on_board=False)
    s.place("#FLG3", "power", "PWR_FLAG", "PWR_FLAG", 530, 40, "", {"1": "PRE"}, in_bom=False, on_board=False)
    s.place("#PWR1", "power", "GND", "GND", 500, 60, "", {"1": "GND"}, in_bom=False, on_board=False)
    s.place("#PWR2", "power", "+5V", "+5V", 530, 60, "", {"1": "+5V"}, in_bom=False, on_board=False)

    for pin in ("6", "8", "10", "12"):
        unit = {"6": 3, "8": 4, "10": 5, "12": 6}[pin]
        s.no_connect("U3", unit, pin)
    for pin, unit in (("6", 2), ("8", 3), ("11", 4)):
        s.no_connect("U4", unit, pin)

    s.text("XLR mute rev D. Pins 2 and 3 stay DC-continuous. Mute shunts audio and nulls the residual.", 15, 12, 2.2)
    s.text("AUDIO: J1 to J2 straight through. C1/C2 and C10/C11 are back-to-back pairs in parallel. U1 and U5 short SHUNT to COLD.", 15, 18, 1.6)
    s.text("POWER: center-negative DC jack. Pin 1 center is GND, pin 2 sleeve is positive. SS14, 82 ohm, BZX84-C13. No phantom current.", 195, 22, 1.6)
    s.text("LOGIC: momentary footswitch, HOLD-PASS / HOLD-MUTE, 74HC14 debounce, 74HC86.", 15, 158, 1.6)
    s.text("DRIVER: 47 ms ramp into a Darlington follower. Each GAQY212G2S LED has 220 ohm. Board power is the DC jack.", 320, 168, 1.6)
    s.text("NULL: TLV9062S senses each pin through 100 pF and drives the pin through 100 uF 63 V polymer pairs. Shutdown when unmuted.", 15, 305, 1.6)

    # Mid-supply reference. The nulling amplifiers run from the DC jack, not from phantom.
    s.place("R19", "Device", "R", "10k", 40, 330, "Resistor_SMD:R_0603_1608Metric",
            {"1": "+5V", "2": "VMID"}, lcsc="C25804")
    s.place("R20", "Device", "R", "10k", 70, 330, "Resistor_SMD:R_0603_1608Metric",
            {"1": "VMID", "2": "GND"}, lcsc="C25804")
    s.place("C16", "Device", "C", "10uF", 100, 330, "Capacitor_SMD:C_0805_2012Metric",
            {"1": "VMID", "2": "GND"}, lcsc="C15850")
    s.place("R21", "Device", "R", "10k", 140, 330, "Resistor_SMD:R_0603_1608Metric",
            {"1": "MUTE_REQ", "2": "GND"}, lcsc="C25804")
    s.place("R22", "Device", "R", "100k", 175, 330, "Resistor_SMD:R_0603_1608Metric",
            {"1": "CLAMP", "2": "GND"}, lcsc="C25803")

    s.place("U6", "xlr", "TLV9062S", "TLV9062SIDGSR", 250, 360, "Package_SO:VSSOP-10_3x3mm_P0.5mm",
            {"1": "DRV_H", "2": "INV_H", "3": "VMID", "4": "GND", "5": "MUTE_REQ",
             "6": "MUTE_REQ", "7": "VMID", "8": "INV_C", "9": "DRV_C", "10": "+5V"},
            lcsc="C2058005")
    s.place("C17", "Device", "C", "100nF", 290, 330, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "+5V", "2": "GND"}, lcsc="C14663")

    # Hot pin nulling. 100 pF sense, integrator, 1 ohm drive, back-to-back 100 uF 63 V.
    s.place("C18", "Device", "C", "100pF", 40, 370, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "HOT", "2": "SNS_H"}, lcsc="C44567")
    s.place("R23", "Device", "R", "10M", 70, 370, "Resistor_SMD:R_0603_1608Metric",
            {"1": "SNS_H", "2": "VMID"}, lcsc="C114606")
    s.place("R24", "Device", "R", "1k", 100, 370, "Resistor_SMD:R_0603_1608Metric",
            {"1": "SNS_H", "2": "INV_H"}, lcsc="C21190")
    s.place("R25", "Device", "R", "4.7k", 140, 370, "Resistor_SMD:R_0603_1608Metric",
            {"1": "DRV_H", "2": "FB_H"}, lcsc="C2907034")
    s.place("C19", "Device", "C", "22pF", 175, 370, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "FB_H", "2": "INV_H"}, lcsc="C376775")
    s.place("Q4", "Transistor_FET", "2N7002", "2N7002", 210, 370, "Package_TO_SOT_SMD:SOT-23",
            {"1": "CLAMP", "2": "INV_H", "3": "FB_H"}, lcsc="C8545")
    s.place("R26", "Device", "R", "1", 330, 370, "Resistor_SMD:R_0603_1608Metric",
            {"1": "DRV_H", "2": "INJ_H"}, lcsc="C163871")
    s.place("R27", "Device", "R", "1M", 365, 370, "Resistor_SMD:R_0603_1608Metric",
            {"1": "INJ_H", "2": "VMID"}, lcsc="C103201")
    s.place("C20", "Device", "C_Polarized", "100uF 63V", 410, 360, "Capacitor_SMD:CP_Elec_10x10.5",
            {"1": "INJ_H", "2": "CAPH"}, lcsc="C54321630")
    s.place("C21", "Device", "C_Polarized", "100uF 63V", 450, 360, "Capacitor_SMD:CP_Elec_10x10.5",
            {"1": "HOT", "2": "CAPH"}, lcsc="C54321630")

    # Cold pin nulling, same values.
    s.place("C22", "Device", "C", "100pF", 40, 410, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "COLD", "2": "SNS_C"}, lcsc="C44567")
    s.place("R28", "Device", "R", "10M", 70, 410, "Resistor_SMD:R_0603_1608Metric",
            {"1": "SNS_C", "2": "VMID"}, lcsc="C114606")
    s.place("R29", "Device", "R", "1k", 100, 410, "Resistor_SMD:R_0603_1608Metric",
            {"1": "SNS_C", "2": "INV_C"}, lcsc="C21190")
    s.place("R30", "Device", "R", "4.7k", 140, 410, "Resistor_SMD:R_0603_1608Metric",
            {"1": "DRV_C", "2": "FB_C"}, lcsc="C2907034")
    s.place("C23", "Device", "C", "22pF", 175, 410, "Capacitor_SMD:C_0603_1608Metric",
            {"1": "FB_C", "2": "INV_C"}, lcsc="C376775")
    s.place("Q5", "Transistor_FET", "2N7002", "2N7002", 210, 410, "Package_TO_SOT_SMD:SOT-23",
            {"1": "CLAMP", "2": "INV_C", "3": "FB_C"}, lcsc="C8545")
    s.place("R31", "Device", "R", "1", 330, 410, "Resistor_SMD:R_0603_1608Metric",
            {"1": "DRV_C", "2": "INJ_C"}, lcsc="C163871")
    s.place("R32", "Device", "R", "1M", 365, 410, "Resistor_SMD:R_0603_1608Metric",
            {"1": "INJ_C", "2": "VMID"}, lcsc="C103201")
    s.place("C24", "Device", "C_Polarized", "100uF 63V", 410, 400, "Capacitor_SMD:CP_Elec_10x10.5",
            {"1": "INJ_C", "2": "CAPC"}, lcsc="C54321630")
    s.place("C25", "Device", "C_Polarized", "100uF 63V", 450, 400, "Capacitor_SMD:CP_Elec_10x10.5",
            {"1": "COLD", "2": "CAPC"}, lcsc="C54321630")
    s.text("HOLD-PASS: SW1 to +5 V. HOLD-MUTE: SW1 to GND. Momentary footswitch closes tip to sleeve while pressed. DC 9-12 V, center negative.", 15, 290, 1.5)

    ROOT.mkdir(parents=True, exist_ok=True)
    s.write(ROOT / "xlr-mute-switch.kicad_sch")
    print("wrote schematic")


if __name__ == "__main__":
    build()
