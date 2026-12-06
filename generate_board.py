"""Generate KiCad 10 schematic and 2-layer PCB for ATtiny85 driving 4 corner WS2812B LEDs.

Rev 1.1 features:
- 50 x 50 mm 2-layer PCB with R3.0 mm rounded corners & solid B.Cu GND copper pour
- 2x symmetric M3 mounting holes (H1, H2; 37.0 mm spacing)
- AO3401A P-MOSFET zero-drop reverse polarity protection on 5V screw terminal input
- DIP-8 ATtiny85-20P socket, 6-pin AVR ISP header, MODE button, 3-pin DOUT expansion
- 4x WS2812B 5050 LEDs at the 4 corners with dedicated 100 nF decoupling caps
"""

from __future__ import annotations

import copy
import json
import math
import uuid
from pathlib import Path

import sexpdata
from sexpdata import Symbol

KICAD_SHARE = Path(r"C:\Program Files\KiCad\10.0\share\kicad")
SYM_DIR = KICAD_SHARE / "symbols"
FP_DIR = KICAD_SHARE / "footprints"
OUT_DIR = Path(__file__).resolve().parent
PROJ_NAME = "attiny85_ws2812x4"


def new_uuid(seed: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"pcb-workspace.{PROJ_NAME}.{seed}"))


def _find_raw_symbol(tree: list, sym_name: str) -> list:
    for item in tree[1:]:
        if (
            isinstance(item, list)
            and len(item) >= 2
            and item[0] == Symbol("symbol")
            and item[1] == sym_name
        ):
            return copy.deepcopy(item)
    raise ValueError(f"Symbol {sym_name} not found")


def extract_symbol(lib_file: str, sym_name: str, full_name: str) -> list:
    """Extract a symbol from a KiCad symbol library, flattening (extends ...) if present."""
    tree = sexpdata.loads((SYM_DIR / lib_file).read_text(encoding="utf-8"))
    sym = _find_raw_symbol(tree, sym_name)

    extends_name = None
    for ch in sym[2:]:
        if isinstance(ch, list) and ch and ch[0] == Symbol("extends"):
            extends_name = ch[1]
            break

    if extends_name is None:
        sym[1] = full_name
        return sym

    parent = _find_raw_symbol(tree, extends_name)
    child_props: dict[str, list] = {}
    for ch in sym[2:]:
        if isinstance(ch, list) and ch and ch[0] == Symbol("property"):
            child_props[ch[1]] = ch

    merged: list = [Symbol("symbol"), full_name]
    seen_props: set[str] = set()
    for ch in parent[2:]:
        if isinstance(ch, list) and ch:
            if ch[0] == Symbol("property"):
                pname = ch[1]
                seen_props.add(pname)
                merged.append(child_props.get(pname, ch))
                continue
            if ch[0] == Symbol("symbol") and isinstance(ch[1], str):
                sub = copy.deepcopy(ch)
                if sub[1].startswith(f"{extends_name}_"):
                    sub[1] = sym_name + sub[1][len(extends_name) :]
                merged.append(sub)
                continue
        merged.append(ch)

    for pname, prop in child_props.items():
        if pname not in seen_props:
            merged.append(prop)
    return merged


def make_sch_property(
    name: str,
    value: str,
    x: float,
    y: float,
    rot: float = 0,
    hide: bool = False,
) -> list:
    effects: list = [
        Symbol("effects"),
        [Symbol("font"), [Symbol("size"), 1.27, 1.27]],
    ]
    if hide:
        effects.append([Symbol("hide"), Symbol("yes")])
    return [Symbol("property"), name, value, [Symbol("at"), x, y, rot], effects]


def make_sch_symbol(
    lib_id: str,
    ref: str,
    value: str,
    footprint: str,
    x: float,
    y: float,
    rot: float,
    pins: list[str],
    sheet_uuid: str,
    mirror: str | None = None,
    in_bom: bool = True,
    on_board: bool = True,
    ref_offset: tuple[float, float] = (0, -5.08),
    val_offset: tuple[float, float] = (0, 5.08),
    hide_ref: bool = False,
    hide_val: bool = False,
) -> list:
    node: list = [
        Symbol("symbol"),
        [Symbol("lib_id"), lib_id],
        [Symbol("at"), x, y, rot],
    ]
    if mirror:
        node.append([Symbol("mirror"), Symbol(mirror)])
    node.extend(
        [
            [Symbol("unit"), 1],
            [Symbol("exclude_from_sim"), Symbol("no")],
            [Symbol("in_bom"), Symbol("yes" if in_bom else "no")],
            [Symbol("on_board"), Symbol("yes" if on_board else "no")],
            [Symbol("dnp"), Symbol("no")],
            [Symbol("fields_autoplaced"), Symbol("yes")],
            [Symbol("uuid"), new_uuid(f"sch-sym-{ref}")],
            make_sch_property("Reference", ref, x + ref_offset[0], y + ref_offset[1], hide=hide_ref),
            make_sch_property("Value", value, x + val_offset[0], y + val_offset[1], hide=hide_val),
            make_sch_property("Footprint", footprint, x, y, hide=True),
            make_sch_property("Datasheet", "~", x, y, hide=True),
            make_sch_property("Description", "", x, y, hide=True),
        ]
    )
    for pin_num in pins:
        node.append(
            [Symbol("pin"), pin_num, [Symbol("uuid"), new_uuid(f"sch-pin-{ref}-{pin_num}")]]
        )
    node.append(
        [
            Symbol("instances"),
            [
                Symbol("project"),
                PROJ_NAME,
                [
                    Symbol("path"),
                    f"/{sheet_uuid}",
                    [Symbol("reference"), ref],
                    [Symbol("unit"), 1],
                ],
            ],
        ]
    )
    return node


def make_wire(x1: float, y1: float, x2: float, y2: float, tag: str) -> list:
    return [
        Symbol("wire"),
        [Symbol("pts"), [Symbol("xy"), round(x1, 4), round(y1, 4)], [Symbol("xy"), round(x2, 4), round(y2, 4)]],
        [Symbol("stroke"), [Symbol("width"), 0], [Symbol("type"), Symbol("default")]],
        [Symbol("uuid"), new_uuid(f"wire-{tag}")],
    ]


def make_junction(x: float, y: float, tag: str) -> list:
    return [
        Symbol("junction"),
        [Symbol("at"), round(x, 4), round(y, 4)],
        [Symbol("diameter"), 0],
        [Symbol("color"), 0, 0, 0, 0],
        [Symbol("uuid"), new_uuid(f"junc-{tag}")],
    ]


def make_label(text: str, x: float, y: float, rot: float = 0, justify: str = "left") -> list:
    return [
        Symbol("label"),
        text,
        [Symbol("at"), round(x, 4), round(y, 4), rot],
        [
            Symbol("effects"),
            [Symbol("font"), [Symbol("size"), 1.27, 1.27]],
            [Symbol("justify"), Symbol(justify), Symbol("bottom")],
        ],
        [Symbol("uuid"), new_uuid(f"label-{text}-{x}-{y}")],
    ]


def make_sch_text(text: str, x: float, y: float) -> list:
    return [
        Symbol("text"),
        text,
        [Symbol("exclude_from_sim"), Symbol("no")],
        [Symbol("at"), x, y, 0],
        [
            Symbol("effects"),
            [Symbol("font"), [Symbol("size"), 2.0, 2.0], [Symbol("bold"), Symbol("yes")]],
            [Symbol("justify"), Symbol("left")],
        ],
        [Symbol("uuid"), new_uuid(f"sch-txt-{text}-{x}-{y}")],
    ]


def build_schematic() -> list:
    sheet_uuid = new_uuid("root-sheet")
    lib_symbols = [
        Symbol("lib_symbols"),
        extract_symbol("MCU_Microchip_ATtiny.kicad_sym", "ATtiny85-20P", "MCU_Microchip_ATtiny:ATtiny85-20P"),
        extract_symbol("LED.kicad_sym", "WS2812B", "LED:WS2812B"),
        extract_symbol("Connector.kicad_sym", "AVR-ISP-6", "Connector:AVR-ISP-6"),
        extract_symbol("Connector.kicad_sym", "Screw_Terminal_01x02", "Connector:Screw_Terminal_01x02"),
        extract_symbol("Connector_Generic.kicad_sym", "Conn_01x03", "Connector_Generic:Conn_01x03"),
        extract_symbol("Switch.kicad_sym", "SW_Push", "Switch:SW_Push"),
        extract_symbol("Transistor_FET.kicad_sym", "AO3401A", "Transistor_FET:AO3401A"),
        extract_symbol("Mechanical.kicad_sym", "MountingHole", "Mechanical:MountingHole"),
        extract_symbol("Device.kicad_sym", "C", "Device:C"),
        extract_symbol("Device.kicad_sym", "C_Polarized", "Device:C_Polarized"),
        extract_symbol("Device.kicad_sym", "R", "Device:R"),
        extract_symbol("power.kicad_sym", "+5V", "power:+5V"),
        extract_symbol("power.kicad_sym", "GND", "power:GND"),
        extract_symbol("power.kicad_sym", "PWR_FLAG", "power:PWR_FLAG"),
    ]

    items: list = [
        Symbol("kicad_sch"),
        [Symbol("version"), 20250114],
        [Symbol("generator"), "eeschema"],
        [Symbol("generator_version"), "9.0"],
        [Symbol("uuid"), sheet_uuid],
        [Symbol("paper"), "A3"],
        [
            Symbol("title_block"),
            [Symbol("title"), "ATtiny85 4x WS2812B Corner LED Controller"],
            [Symbol("date"), "2026-12-03"],
            [Symbol("rev"), "1.1"],
            [Symbol("comment"), 1, "5V Screw Terminal + AO3401A Rev-Pol | DIP-8 ATtiny85 | ISP-6 | Mode Btn | 2x M3"],
        ],
        lib_symbols,
    ]

    pwr_idx = 0

    def add_pwr(kind: str, x: float, y: float, rot: float = 0) -> None:
        nonlocal pwr_idx
        pwr_idx += 1
        prefix = "#FLG" if kind == "PWR_FLAG" else "#PWR"
        ref = f"{prefix}{pwr_idx:02d}"
        val_off = (0, -2.54) if kind == "+5V" else (0, 3.81)
        items.append(
            make_sch_symbol(
                f"power:{kind}",
                ref,
                kind,
                "",
                x,
                y,
                rot,
                ["1"],
                sheet_uuid,
                in_bom=False,
                on_board=False,
                ref_offset=(0, -6.35),
                val_offset=val_off,
                hide_ref=True,
            )
        )

    # =========================================================================
    # SECTION 1: POWER INPUT + P-MOSFET REVERSE POLARITY PROTECTION
    # =========================================================================
    items.append(make_sch_text("1. 5V Power Input & Reverse Polarity Protection", 20.32, 30.48))

    # J1 Screw_Terminal_01x02 at (33.02, 53.34, 0, mirror=y)
    #   Pin 1 (5V_RAW): (38.10, 53.34), Pin 2 (GND): (38.10, 55.88)
    items.append(
        make_sch_symbol(
            "Connector:Screw_Terminal_01x02",
            "J1",
            "5V_IN",
            "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
            33.02,
            53.34,
            0,
            ["1", "2"],
            sheet_uuid,
            mirror="y",
            ref_offset=(0, -5.08),
            val_offset=(0, 6.35),
        )
    )
    # Q1 AO3401A (P-MOSFET) at (58.42, 55.88, 90):
    #   Pin 3 (D, 5V_RAW): (58.42 - 5.08, 55.88 - 2.54) = (53.34, 53.34)
    #   Pin 2 (S, +5V):    (58.42 + 5.08, 55.88 - 2.54) = (63.50, 53.34)
    #   Pin 1 (G, GND):    (58.42, 55.88 + 5.08)        = (58.42, 60.96)
    items.append(
        make_sch_symbol(
            "Transistor_FET:AO3401A",
            "Q1",
            "AO3401A",
            "Package_TO_SOT_SMD:SOT-23",
            58.42,
            55.88,
            90,
            ["1", "2", "3"],
            sheet_uuid,
            ref_offset=(0, -8.89),
            val_offset=(0, -6.35),
        )
    )
    # C1 100uF at (91.44, 60.96, 0) -> Pin 1 (+): (91.44, 57.15), Pin 2 (-): (91.44, 64.77)
    items.append(
        make_sch_symbol(
            "Device:C_Polarized",
            "C1",
            "100uF/16V",
            "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm",
            91.44,
            60.96,
            0,
            ["1", "2"],
            sheet_uuid,
            ref_offset=(3.81, -2.54),
            val_offset=(3.81, 2.54),
        )
    )
    # 5V_RAW wire J1.1 -> Q1.D
    items.extend(
        [
            make_wire(38.10, 53.34, 53.34, 53.34, "5v-raw"),
            make_label("5V_RAW", 41.91, 53.34),
        ]
    )
    # Protected +5V rail from Q1.S -> +5V, PWR_FLAG, C1.1
    items.extend(
        [
            make_wire(63.50, 53.34, 71.12, 53.34, "p5v-1"),
            make_wire(71.12, 53.34, 81.28, 53.34, "p5v-2"),
            make_wire(81.28, 53.34, 91.44, 53.34, "p5v-3"),
            make_wire(91.44, 53.34, 91.44, 57.15, "p5v-c1"),
            make_wire(71.12, 53.34, 71.12, 45.72, "p5v-sym"),
            make_wire(81.28, 53.34, 81.28, 45.72, "p5v-flg"),
            make_junction(71.12, 53.34, "p5v-1"),
            make_junction(81.28, 53.34, "p5v-2"),
        ]
    )
    add_pwr("+5V", 71.12, 45.72)
    add_pwr("PWR_FLAG", 81.28, 45.72)

    # GND rail: J1.2 -> Q1.G -> GND -> PWR_FLAG -> C1.2
    items.extend(
        [
            make_wire(38.10, 55.88, 45.72, 55.88, "pgnd-1"),
            make_wire(45.72, 55.88, 45.72, 68.58, "pgnd-2"),
            make_wire(45.72, 68.58, 58.42, 68.58, "pgnd-q1-h"),
            make_wire(58.42, 68.58, 58.42, 60.96, "pgnd-q1-v"),
            make_wire(58.42, 68.58, 71.12, 68.58, "pgnd-3"),
            make_wire(71.12, 68.58, 71.12, 73.66, "pgnd-sym"),
            make_wire(71.12, 68.58, 81.28, 68.58, "pgnd-4"),
            make_wire(81.28, 68.58, 81.28, 73.66, "pgnd-flg"),
            make_wire(81.28, 68.58, 91.44, 68.58, "pgnd-5"),
            make_wire(91.44, 68.58, 91.44, 64.77, "pgnd-c1"),
            make_junction(58.42, 68.58, "pgnd-q1"),
            make_junction(71.12, 68.58, "pgnd-1"),
            make_junction(81.28, 68.58, "pgnd-2"),
        ]
    )
    add_pwr("GND", 71.12, 73.66)
    add_pwr("PWR_FLAG", 81.28, 73.66, rot=180)

    # Mounting Holes (Mechanical, no pins)
    items.append(make_sch_text("Mounting Holes (2x M3)", 20.32, 93.98))
    items.append(
        make_sch_symbol(
            "Mechanical:MountingHole",
            "H1",
            "M3",
            "MountingHole:MountingHole_3.2mm_M3",
            33.02,
            104.14,
            0,
            [],
            sheet_uuid,
            in_bom=False,
            on_board=True,
            ref_offset=(0, -3.81),
            val_offset=(0, 3.81),
        )
    )
    items.append(
        make_sch_symbol(
            "Mechanical:MountingHole",
            "H2",
            "M3",
            "MountingHole:MountingHole_3.2mm_M3",
            53.34,
            104.14,
            0,
            [],
            sheet_uuid,
            in_bom=False,
            on_board=True,
            ref_offset=(0, -3.81),
            val_offset=(0, 3.81),
        )
    )

    # =========================================================================
    # SECTION 2: MCU (ATtiny85) + Decoupling + Pull-ups + Mode Button
    # =========================================================================
    items.append(make_sch_text("2. ATtiny85 MCU, Reset Pull-up & Mode Button", 119.38, 30.48))

    # U1 ATtiny85-20P at (154.94, 68.58, 0):
    #   Pin 8 (VCC):    (154.94, 53.34)
    #   Pin 4 (GND):    (154.94, 83.82)
    #   Pin 5 (PB0):    (170.18, 60.96) -> MOSI
    #   Pin 6 (PB1):    (170.18, 63.50) -> MISO
    #   Pin 7 (PB2):    (170.18, 66.04) -> SCK
    #   Pin 2 (PB3):    (170.18, 68.58) -> BTN
    #   Pin 3 (PB4):    (170.18, 71.12) -> LED_MCU
    #   Pin 1 (~RESET): (170.18, 73.66) -> RESET
    items.append(
        make_sch_symbol(
            "MCU_Microchip_ATtiny:ATtiny85-20P",
            "U1",
            "ATtiny85-20P",
            "Package_DIP:DIP-8_W7.62mm_Socket",
            154.94,
            68.58,
            0,
            ["1", "2", "3", "4", "5", "6", "7", "8"],
            sheet_uuid,
            ref_offset=(-12.7, -15.24),
            val_offset=(-12.7, 15.24),
        )
    )
    items.append(
        make_sch_symbol(
            "Device:C",
            "C2",
            "100nF",
            "Capacitor_SMD:C_0805_2012Metric",
            137.16,
            68.58,
            0,
            ["1", "2"],
            sheet_uuid,
            ref_offset=(-3.81, -2.54),
            val_offset=(-3.81, 2.54),
        )
    )
    items.extend(
        [
            make_wire(154.94, 53.34, 154.94, 48.26, "u1-vcc-1"),
            make_wire(154.94, 48.26, 137.16, 48.26, "u1-vcc-2"),
            make_wire(137.16, 48.26, 137.16, 64.77, "u1-c2-1"),
            make_wire(154.94, 48.26, 154.94, 43.18, "u1-vcc-sym"),
            make_junction(154.94, 48.26, "u1-vcc"),
            make_wire(154.94, 83.82, 154.94, 88.90, "u1-gnd-1"),
            make_wire(154.94, 88.90, 137.16, 88.90, "u1-gnd-2"),
            make_wire(137.16, 88.90, 137.16, 72.39, "u1-c2-2"),
            make_wire(154.94, 88.90, 154.94, 93.98, "u1-gnd-sym"),
            make_junction(154.94, 88.90, "u1-gnd"),
        ]
    )
    add_pwr("+5V", 154.94, 43.18)
    add_pwr("GND", 154.94, 93.98)

    items.extend(
        [
            make_wire(170.18, 60.96, 185.42, 60.96, "u1-mosi"),
            make_label("MOSI", 185.42, 60.96, justify="right"),
            make_wire(170.18, 63.50, 185.42, 63.50, "u1-miso"),
            make_label("MISO", 185.42, 63.50, justify="right"),
            make_wire(170.18, 66.04, 185.42, 66.04, "u1-sck"),
            make_label("SCK", 185.42, 66.04, justify="right"),
            make_wire(170.18, 68.58, 185.42, 68.58, "u1-btn"),
            make_label("BTN", 185.42, 68.58, justify="right"),
            make_wire(170.18, 71.12, 190.50, 71.12, "u1-led-mcu"),
            make_label("LED_MCU", 175.26, 71.12),
            make_wire(170.18, 73.66, 185.42, 73.66, "u1-reset"),
            make_label("RESET", 185.42, 73.66, justify="right"),
        ]
    )

    # R2 (330 Ohm series resistor) at (194.31, 71.12, 90)
    items.append(
        make_sch_symbol(
            "Device:R",
            "R2",
            "330",
            "Resistor_SMD:R_0805_2012Metric",
            194.31,
            71.12,
            90,
            ["1", "2"],
            sheet_uuid,
            ref_offset=(0, -3.81),
            val_offset=(0, 3.81),
        )
    )
    items.extend(
        [
            make_wire(198.12, 71.12, 213.36, 71.12, "r2-out"),
            make_label("LED_DIN1", 213.36, 71.12, justify="right"),
        ]
    )

    # R1 (10k Reset Pull-up)
    items.append(
        make_sch_symbol(
            "Device:R",
            "R1",
            "10k",
            "Resistor_SMD:R_0805_2012Metric",
            195.58,
            93.98,
            0,
            ["1", "2"],
            sheet_uuid,
            ref_offset=(3.81, -2.54),
            val_offset=(3.81, 2.54),
        )
    )
    items.extend(
        [
            make_wire(195.58, 90.17, 195.58, 86.36, "r1-5v"),
            make_wire(195.58, 97.79, 195.58, 101.60, "r1-rst-1"),
            make_wire(195.58, 101.60, 205.74, 101.60, "r1-rst-2"),
            make_label("RESET", 205.74, 101.60, justify="right"),
        ]
    )
    add_pwr("+5V", 195.58, 86.36)

    # R3 (10k Button Pull-up) + SW1 (MODE)
    items.append(
        make_sch_symbol(
            "Device:R",
            "R3",
            "10k",
            "Resistor_SMD:R_0805_2012Metric",
            228.60,
            93.98,
            0,
            ["1", "2"],
            sheet_uuid,
            ref_offset=(3.81, -2.54),
            val_offset=(3.81, 2.54),
        )
    )
    items.append(
        make_sch_symbol(
            "Switch:SW_Push",
            "SW1",
            "MODE",
            "Button_Switch_THT:SW_PUSH_6mm",
            238.76,
            101.60,
            0,
            ["1", "2"],
            sheet_uuid,
            ref_offset=(0, -5.08),
            val_offset=(0, 3.81),
        )
    )
    items.extend(
        [
            make_wire(228.60, 90.17, 228.60, 86.36, "r3-5v"),
            make_wire(228.60, 97.79, 228.60, 101.60, "r3-btn-1"),
            make_wire(228.60, 101.60, 218.44, 101.60, "r3-btn-lbl"),
            make_wire(228.60, 101.60, 233.68, 101.60, "r3-sw1"),
            make_junction(228.60, 101.60, "r3-btn"),
            make_label("BTN", 218.44, 101.60),
            make_wire(243.84, 101.60, 248.92, 101.60, "sw1-gnd-1"),
            make_wire(248.92, 101.60, 248.92, 109.22, "sw1-gnd-2"),
        ]
    )
    add_pwr("+5V", 228.60, 86.36)
    add_pwr("GND", 248.92, 109.22)

    # =========================================================================
    # SECTION 3: AVR ISP-6 PROGRAMMING HEADER (Top-Right)
    # =========================================================================
    items.append(make_sch_text("3. AVR 6-Pin ISP Header", 271.78, 30.48))

    items.append(
        make_sch_symbol(
            "Connector:AVR-ISP-6",
            "J2",
            "AVR-ISP-6",
            "Connector_PinHeader_2.54mm:PinHeader_2x03_P2.54mm_Vertical",
            287.02,
            60.96,
            0,
            ["1", "2", "3", "4", "5", "6"],
            sheet_uuid,
            ref_offset=(-10.16, -7.62),
            val_offset=(-10.16, 7.62),
        )
    )
    items.extend(
        [
            make_wire(284.48, 48.26, 284.48, 43.18, "j2-vcc"),
            make_wire(284.48, 71.12, 284.48, 76.20, "j2-gnd"),
            make_wire(297.18, 55.88, 312.42, 55.88, "j2-miso"),
            make_label("MISO", 312.42, 55.88, justify="right"),
            make_wire(297.18, 58.42, 312.42, 58.42, "j2-mosi"),
            make_label("MOSI", 312.42, 58.42, justify="right"),
            make_wire(297.18, 60.96, 312.42, 60.96, "j2-sck"),
            make_label("SCK", 312.42, 60.96, justify="right"),
            make_wire(297.18, 63.50, 312.42, 63.50, "j2-rst"),
            make_label("RESET", 312.42, 63.50, justify="right"),
        ]
    )
    add_pwr("+5V", 284.48, 43.18)
    add_pwr("GND", 284.48, 76.20)

    # =========================================================================
    # SECTION 4: 4x WS2812B DAISY CHAIN + DECOUPLING + EXPANSION HEADER
    # =========================================================================
    items.append(make_sch_text("4. 4x WS2812B Corner LEDs & DOUT Expansion", 20.32, 134.62))

    led_xs = [68.58, 139.70, 210.82, 281.94]
    led_y = 165.10
    in_labels = ["LED_DIN1", "LED_D1_D2", "LED_D2_D3", "LED_D3_D4"]
    out_labels = ["LED_D1_D2", "LED_D2_D3", "LED_D3_D4", "LED_DOUT"]

    for idx, lx in enumerate(led_xs):
        d_ref = f"D{idx + 1}"
        c_ref = f"C{idx + 3}"
        items.append(
            make_sch_symbol(
                "LED:WS2812B",
                d_ref,
                "WS2812B",
                "LED_SMD:LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm",
                lx,
                led_y,
                0,
                ["1", "2", "3", "4"],
                sheet_uuid,
                ref_offset=(-5.08, -7.62),
                val_offset=(-5.08, 7.62),
            )
        )
        cx = lx - 22.86
        items.append(
            make_sch_symbol(
                "Device:C",
                c_ref,
                "100nF",
                "Capacitor_SMD:C_0805_2012Metric",
                cx,
                led_y,
                0,
                ["1", "2"],
                sheet_uuid,
                ref_offset=(-3.81, -2.54),
                val_offset=(-3.81, 2.54),
            )
        )
        vdd_y = led_y - 12.70
        gnd_y = led_y + 12.70
        items.extend(
            [
                make_wire(lx, led_y - 7.62, lx, vdd_y, f"{d_ref}-vdd-1"),
                make_wire(lx, vdd_y, cx, vdd_y, f"{d_ref}-vdd-2"),
                make_wire(cx, vdd_y, cx, led_y - 3.81, f"{c_ref}-1"),
                make_wire(lx, vdd_y, lx, vdd_y - 5.08, f"{d_ref}-vdd-sym"),
                make_junction(lx, vdd_y, f"{d_ref}-vdd"),
                make_wire(lx, led_y + 7.62, lx, gnd_y, f"{d_ref}-gnd-1"),
                make_wire(lx, gnd_y, cx, gnd_y, f"{d_ref}-gnd-2"),
                make_wire(cx, gnd_y, cx, led_y + 3.81, f"{c_ref}-2"),
                make_wire(lx, gnd_y, lx, gnd_y + 5.08, f"{d_ref}-gnd-sym"),
                make_junction(lx, gnd_y, f"{d_ref}-gnd"),
            ]
        )
        add_pwr("+5V", lx, vdd_y - 5.08)
        add_pwr("GND", lx, gnd_y + 5.08)

        items.append(make_wire(lx - 7.62, led_y, lx - 17.78, led_y, f"{d_ref}-din"))
        items.append(make_label(in_labels[idx], lx - 17.78, led_y, justify="left"))
        items.append(make_wire(lx + 7.62, led_y, lx + 20.32, led_y, f"{d_ref}-dout"))
        items.append(make_label(out_labels[idx], lx + 20.32, led_y, justify="right"))

    # J3 3-pin Expansion Header (+5V, DOUT, GND)
    items.append(
        make_sch_symbol(
            "Connector_Generic:Conn_01x03",
            "J3",
            "LED_EXT",
            "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
            345.44,
            165.10,
            0,
            ["1", "2", "3"],
            sheet_uuid,
            ref_offset=(0, -6.35),
            val_offset=(0, 6.35),
        )
    )
    items.extend(
        [
            make_wire(340.36, 162.56, 332.74, 162.56, "j3-5v-1"),
            make_wire(332.74, 162.56, 332.74, 152.40, "j3-5v-2"),
            make_wire(340.36, 165.10, 325.12, 165.10, "j3-dout"),
            make_label("LED_DOUT", 325.12, 165.10, justify="left"),
            make_wire(340.36, 167.64, 332.74, 167.64, "j3-gnd-1"),
            make_wire(332.74, 167.64, 332.74, 177.80, "j3-gnd-2"),
        ]
    )
    add_pwr("+5V", 332.74, 152.40)
    add_pwr("GND", 332.74, 177.80)

    items.append([Symbol("sheet_instances"), [Symbol("path"), "/", [Symbol("page"), "1"]]])
    return items


# =============================================================================
# PCB GENERATION HELPERS
# =============================================================================


def fp_pad_board_pos(fx: float, fy: float, rot_deg: float, px: float, py: float) -> tuple[float, float]:
    r = math.radians(rot_deg)
    c, s = math.cos(r), math.sin(r)
    bx = fx + px * c + py * s
    by = fy - px * s + py * c
    return (round(bx, 4), round(by, 4))


def load_pcb_footprint(
    rel_path: str,
    lib_fp_name: str,
    ref: str,
    value: str,
    x: float,
    y: float,
    rot: float,
    pad_nets: dict[str, tuple[int, str]],
    ref_at: tuple[float, float, float] | None = None,
    pad_thermal_widths: dict[str, float] | None = None,
) -> tuple[list, dict[str, list[tuple[float, float]]]]:
    fp = sexpdata.loads((FP_DIR / rel_path).read_text(encoding="utf-8"))
    out: list = [
        Symbol("footprint"),
        lib_fp_name,
        [Symbol("layer"), "F.Cu"],
        [Symbol("uuid"), new_uuid(f"fp-{ref}")],
        [Symbol("at"), x, y, rot],
    ]
    pad_coords: dict[str, list[tuple[float, float]]] = {}
    pad_counter: dict[str, int] = {}

    for item in fp[2:]:
        if isinstance(item, list) and item:
            head = item[0]
            if head in (Symbol("version"), Symbol("generator"), Symbol("generator_version"), Symbol("layer")):
                continue
            if head == Symbol("property") and len(item) >= 3:
                prop = copy.deepcopy(item)
                if prop[1] == "Reference":
                    prop[2] = ref
                    if ref_at is not None:
                        for sub in prop[3:]:
                            if isinstance(sub, list) and sub and sub[0] == Symbol("at"):
                                sub[1], sub[2] = ref_at[0], ref_at[1]
                                if len(sub) >= 4:
                                    sub[3] = ref_at[2]
                                else:
                                    sub.append(ref_at[2])
                elif prop[1] == "Value":
                    prop[2] = value
                out.append(prop)
                continue
            if head == Symbol("pad") and len(item) >= 2:
                pad = copy.deepcopy(item)
                pad_num = str(pad[1])
                pad_counter[pad_num] = pad_counter.get(pad_num, 0) + 1
                for sub in pad[4:]:
                    if isinstance(sub, list) and sub and sub[0] == Symbol("at"):
                        px, py = float(sub[1]), float(sub[2])
                        pad_coords.setdefault(pad_num, []).append(fp_pad_board_pos(x, y, rot, px, py))
                        if rot != 0:
                            base_rot = sub[3] if len(sub) >= 4 else 0
                            new_rot = (base_rot + rot) % 360
                            if len(sub) >= 4:
                                sub[3] = new_rot
                            else:
                                sub.append(new_rot)
                if pad_num in pad_nets:
                    net_id, net_name = pad_nets[pad_num]
                    pad.append([Symbol("net"), net_id, net_name])
                if pad_thermal_widths and pad_num in pad_thermal_widths:
                    pad.append([Symbol("thermal_bridge_width"), pad_thermal_widths[pad_num]])
                pad.append([Symbol("uuid"), new_uuid(f"pad-{ref}-{pad_num}-{pad_counter[pad_num]}")])
                out.append(pad)
                continue
        out.append(copy.deepcopy(item))
    return out, pad_coords


def make_seg(
    p1: tuple[float, float],
    p2: tuple[float, float],
    width: float,
    layer: str,
    net_id: int,
    tag: str,
) -> list:
    return [
        Symbol("segment"),
        [Symbol("start"), round(p1[0], 4), round(p1[1], 4)],
        [Symbol("end"), round(p2[0], 4), round(p2[1], 4)],
        [Symbol("width"), width],
        [Symbol("layer"), layer],
        [Symbol("net"), net_id],
        [Symbol("uuid"), new_uuid(f"seg-{tag}")],
    ]


def chamfer_polyline(pts: list[tuple[float, float]], chamfer: float = 1.0) -> list[tuple[float, float]]:
    """Replace any 90-degree bends in a polyline with clean 45-degree chamfered segments."""
    if chamfer <= 0 or len(pts) < 3:
        return pts
    # First collapse duplicate consecutive points
    clean: list[tuple[float, float]] = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - clean[-1][0], p[1] - clean[-1][1]) > 1e-6:
            clean.append(p)
    if len(clean) < 3:
        return clean

    out: list[tuple[float, float]] = [clean[0]]
    for i in range(1, len(clean) - 1):
        a, b, c = clean[i - 1], clean[i], clean[i + 1]
        vx1, vy1 = b[0] - a[0], b[1] - a[1]
        vx2, vy2 = c[0] - b[0], c[1] - b[1]
        l1 = math.hypot(vx1, vy1)
        l2 = math.hypot(vx2, vy2)
        if l1 < 1e-6 or l2 < 1e-6:
            continue
        ux1, uy1 = vx1 / l1, vy1 / l1
        ux2, uy2 = vx2 / l2, vy2 / l2
        dot = ux1 * ux2 + uy1 * uy2
        # Chamfer right-angle (~90 deg) or sharper bends into exact 45-deg chamfers
        if dot < 0.2:
            d = min(chamfer, 0.42 * l1, 0.42 * l2)
            if d >= 0.15:
                p1 = (round(b[0] - d * ux1, 4), round(b[1] - d * uy1, 4))
                p2 = (round(b[0] + d * ux2, 4), round(b[1] + d * uy2, 4))
                out.append(p1)
                out.append(p2)
                continue
        out.append(b)
    out.append(clean[-1])
    return out


def make_polyline(
    pts: list[tuple[float, float]],
    width: float,
    layer: str,
    net_id: int,
    tag: str,
    chamfer: float = 1.0,
) -> list[list]:
    pts = chamfer_polyline(pts, chamfer=chamfer)
    segs = []
    for i in range(len(pts) - 1):
        if math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) > 1e-6:
            segs.append(make_seg(pts[i], pts[i + 1], width, layer, net_id, f"{tag}-{i}"))
    return segs


def make_via(pt: tuple[float, float], net_id: int, tag: str, size: float = 0.7, drill: float = 0.35) -> list:
    return [
        Symbol("via"),
        [Symbol("at"), round(pt[0], 4), round(pt[1], 4)],
        [Symbol("size"), size],
        [Symbol("drill"), drill],
        [Symbol("layers"), "F.Cu", "B.Cu"],
        [Symbol("net"), net_id],
        [Symbol("uuid"), new_uuid(f"via-{tag}")],
    ]


def make_silk_text(text: str, x: float, y: float, size: float = 1.2, thickness: float = 0.2, rot: float = 0) -> list:
    return [
        Symbol("gr_text"),
        text,
        [Symbol("at"), x, y, rot],
        [Symbol("layer"), "F.SilkS"],
        [Symbol("uuid"), new_uuid(f"silk-{text}-{x}-{y}")],
        [Symbol("effects"), [Symbol("font"), [Symbol("size"), size, size], [Symbol("thickness"), thickness]]],
    ]


def make_rounded_board_outline(x0: float, y0: float, x1: float, y1: float, r: float) -> list[list]:
    """Create a closed Edge.Cuts outline with 4 lines and 4 quarter-circle arcs."""
    d = r / math.sqrt(2.0)

    def edge_line(p1: tuple[float, float], p2: tuple[float, float], tag: str) -> list:
        return [
            Symbol("gr_line"),
            [Symbol("start"), round(p1[0], 4), round(p1[1], 4)],
            [Symbol("end"), round(p2[0], 4), round(p2[1], 4)],
            [Symbol("stroke"), [Symbol("width"), 0.15], [Symbol("type"), Symbol("solid")]],
            [Symbol("layer"), "Edge.Cuts"],
            [Symbol("uuid"), new_uuid(f"edge-{tag}")],
        ]

    def edge_arc(
        p_start: tuple[float, float],
        p_mid: tuple[float, float],
        p_end: tuple[float, float],
        tag: str,
    ) -> list:
        return [
            Symbol("gr_arc"),
            [Symbol("start"), round(p_start[0], 4), round(p_start[1], 4)],
            [Symbol("mid"), round(p_mid[0], 4), round(p_mid[1], 4)],
            [Symbol("end"), round(p_end[0], 4), round(p_end[1], 4)],
            [Symbol("stroke"), [Symbol("width"), 0.15], [Symbol("type"), Symbol("solid")]],
            [Symbol("layer"), "Edge.Cuts"],
            [Symbol("uuid"), new_uuid(f"edge-{tag}")],
        ]

    return [
        # Top edge
        edge_line((x0 + r, y0), (x1 - r, y0), "top"),
        # Top-Right arc
        edge_arc((x1 - r, y0), (x1 - r + d, y0 + r - d), (x1, y0 + r), "tr"),
        # Right edge
        edge_line((x1, y0 + r), (x1, y1 - r), "right"),
        # Bottom-Right arc
        edge_arc((x1, y1 - r), (x1 - r + d, y1 - r + d), (x1 - r, y1), "br"),
        # Bottom edge
        edge_line((x1 - r, y1), (x0 + r, y1), "bottom"),
        # Bottom-Left arc
        edge_arc((x0 + r, y1), (x0 + r - d, y1 - r + d), (x0, y1 - r), "bl"),
        # Left edge
        edge_line((x0, y1 - r), (x0, y0 + r), "left"),
        # Top-Left arc
        edge_arc((x0, y0 + r), (x0 + r - d, y0 + r - d), (x0 + r, y0), "tl"),
    ]


def build_pcb() -> list:
    NET_NONE = (0, "")
    NET_5V = (1, "+5V")
    NET_GND = (2, "GND")
    NET_5V_RAW = (3, "/5V_RAW")
    NET_RESET = (4, "/RESET")
    NET_MOSI = (5, "/MOSI")
    NET_MISO = (6, "/MISO")
    NET_SCK = (7, "/SCK")
    NET_BTN = (8, "/BTN")
    NET_LED_MCU = (9, "/LED_MCU")
    NET_LED_DIN1 = (10, "/LED_DIN1")
    NET_LED_12 = (11, "/LED_D1_D2")
    NET_LED_23 = (12, "/LED_D2_D3")
    NET_LED_34 = (13, "/LED_D3_D4")
    NET_LED_DOUT = (14, "/LED_DOUT")

    all_nets = [
        NET_NONE,
        NET_5V,
        NET_GND,
        NET_5V_RAW,
        NET_RESET,
        NET_MOSI,
        NET_MISO,
        NET_SCK,
        NET_BTN,
        NET_LED_MCU,
        NET_LED_DIN1,
        NET_LED_12,
        NET_LED_23,
        NET_LED_34,
        NET_LED_DOUT,
    ]

    layers = [
        Symbol("layers"),
        [0, "F.Cu", Symbol("signal")],
        [2, "B.Cu", Symbol("signal")],
        [9, "F.Adhes", Symbol("user"), "F.Adhesive"],
        [11, "B.Adhes", Symbol("user"), "B.Adhesive"],
        [13, "F.Paste", Symbol("user")],
        [15, "B.Paste", Symbol("user")],
        [5, "F.SilkS", Symbol("user"), "F.Silkscreen"],
        [7, "B.SilkS", Symbol("user"), "B.Silkscreen"],
        [1, "F.Mask", Symbol("user")],
        [3, "B.Mask", Symbol("user")],
        [17, "Dwgs.User", Symbol("user"), "User.Drawings"],
        [19, "Cmts.User", Symbol("user"), "User.Comments"],
        [21, "Eco1.User", Symbol("user"), "User.Eco1"],
        [23, "Eco2.User", Symbol("user"), "User.Eco2"],
        [25, "Edge.Cuts", Symbol("user")],
        [27, "Margin", Symbol("user")],
        [31, "F.CrtYd", Symbol("user"), "F.Courtyard"],
        [29, "B.CrtYd", Symbol("user"), "B.Courtyard"],
        [35, "F.Fab", Symbol("user")],
        [33, "B.Fab", Symbol("user")],
    ]

    fps: list[list] = []
    pads: dict[str, dict[str, list[tuple[float, float]]]] = {}

    def add_fp(
        rel: str,
        lib_name: str,
        ref: str,
        val: str,
        x: float,
        y: float,
        rot: float,
        p_nets: dict[str, tuple[int, str]],
        ref_at: tuple[float, float, float] | None = None,
        pad_thermal_widths: dict[str, float] | None = None,
    ) -> None:
        fp_node, p_coords = load_pcb_footprint(
            rel, lib_name, ref, val, x, y, rot, p_nets, ref_at, pad_thermal_widths
        )
        fps.append(fp_node)
        pads[ref] = p_coords

    # 1. Four Corner WS2812B LEDs (Board: 50 x 50 mm, R3.0 rounded corners, X=100..150, Y=100..150)
    add_fp(
        r"LED_SMD.pretty\LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm.kicad_mod",
        "LED_SMD:LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm",
        "D1",
        "WS2812B",
        106.5,
        106.5,
        0,
        {"1": NET_5V, "2": NET_LED_12, "3": NET_GND, "4": NET_LED_DIN1},
        ref_at=(0, -3.6, 0),
    )
    add_fp(
        r"LED_SMD.pretty\LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm.kicad_mod",
        "LED_SMD:LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm",
        "D2",
        "WS2812B",
        106.5,
        143.5,
        180,
        {"1": NET_5V, "2": NET_LED_23, "3": NET_GND, "4": NET_LED_12},
        ref_at=(0, -3.6, 180),
    )
    add_fp(
        r"LED_SMD.pretty\LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm.kicad_mod",
        "LED_SMD:LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm",
        "D3",
        "WS2812B",
        143.5,
        143.5,
        180,
        {"1": NET_5V, "2": NET_LED_34, "3": NET_GND, "4": NET_LED_23},
        ref_at=(0, -3.6, 180),
    )
    add_fp(
        r"LED_SMD.pretty\LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm.kicad_mod",
        "LED_SMD:LED_WS2812B_PLCC4_5.0x5.0mm_P3.2mm",
        "D4",
        "WS2812B",
        143.5,
        106.5,
        0,
        {"1": NET_5V, "2": NET_LED_DOUT, "3": NET_GND, "4": NET_LED_34},
        ref_at=(0, -3.6, 0),
    )

    # 2. Dedicated 100nF Decoupling Capacitors for each corner WS2812B
    add_fp(
        r"Capacitor_SMD.pretty\C_0805_2012Metric.kicad_mod",
        "Capacitor_SMD:C_0805_2012Metric",
        "C3",
        "100nF",
        107.0,
        112.0,
        0,
        {"1": NET_5V, "2": NET_GND},
        ref_at=(0, 1.8, 0),
    )
    add_fp(
        r"Capacitor_SMD.pretty\C_0805_2012Metric.kicad_mod",
        "Capacitor_SMD:C_0805_2012Metric",
        "C4",
        "100nF",
        107.0,
        138.0,
        180,
        {"1": NET_5V, "2": NET_GND},
        ref_at=(0, 1.8, 180),
    )
    add_fp(
        r"Capacitor_SMD.pretty\C_0805_2012Metric.kicad_mod",
        "Capacitor_SMD:C_0805_2012Metric",
        "C5",
        "100nF",
        143.0,
        138.0,
        180,
        {"1": NET_5V, "2": NET_GND},
        ref_at=(0, 1.8, 180),
    )
    add_fp(
        r"Capacitor_SMD.pretty\C_0805_2012Metric.kicad_mod",
        "Capacitor_SMD:C_0805_2012Metric",
        "C6",
        "100nF",
        143.0,
        112.0,
        0,
        {"1": NET_5V, "2": NET_GND},
        ref_at=(0, 1.8, 0),
    )

    # 3. Two Symmetric M3 Mounting Holes (37.0 mm horizontal pitch, aligned with corner LED columns)
    add_fp(
        r"MountingHole.pretty\MountingHole_3.2mm_M3.kicad_mod",
        "MountingHole:MountingHole_3.2mm_M3",
        "H1",
        "M3",
        106.5,
        131.5,
        0,
        {},
        ref_at=(4.5, 0, 0),
    )
    add_fp(
        r"MountingHole.pretty\MountingHole_3.2mm_M3.kicad_mod",
        "MountingHole:MountingHole_3.2mm_M3",
        "H2",
        "M3",
        143.5,
        131.5,
        0,
        {},
        ref_at=(-4.5, 0, 0),
    )

    # 4. ATtiny85 DIP-8 Socket centered at X=125.0
    add_fp(
        r"Package_DIP.pretty\DIP-8_W7.62mm_Socket.kicad_mod",
        "Package_DIP:DIP-8_W7.62mm_Socket",
        "U1",
        "ATtiny85-20P",
        121.19,
        120.0,
        0,
        {
            "1": NET_RESET,
            "2": NET_BTN,
            "3": NET_LED_MCU,
            "4": NET_GND,
            "5": NET_MOSI,
            "6": NET_MISO,
            "7": NET_SCK,
            "8": NET_5V,
        },
        ref_at=(3.81, -2.5, 0),
    )
    add_fp(
        r"Capacitor_SMD.pretty\C_0805_2012Metric.kicad_mod",
        "Capacitor_SMD:C_0805_2012Metric",
        "C2",
        "100nF",
        125.0,
        114.5,
        0,
        {"1": NET_5V, "2": NET_GND},
        ref_at=(0, -1.8, 0),
    )

    # 5. Pull-ups & Series Resistor on left of U1
    add_fp(
        r"Resistor_SMD.pretty\R_0805_2012Metric.kicad_mod",
        "Resistor_SMD:R_0805_2012Metric",
        "R1",
        "10k",
        116.5,
        118.0,
        0,
        {"1": NET_5V, "2": NET_RESET},
        ref_at=(0, -1.75, 0),
    )
    add_fp(
        r"Resistor_SMD.pretty\R_0805_2012Metric.kicad_mod",
        "Resistor_SMD:R_0805_2012Metric",
        "R3",
        "10k",
        116.5,
        121.5,
        0,
        {"1": NET_5V, "2": NET_BTN},
        ref_at=(0, -1.75, 0),
    )
    add_fp(
        r"Resistor_SMD.pretty\R_0805_2012Metric.kicad_mod",
        "Resistor_SMD:R_0805_2012Metric",
        "R2",
        "330",
        116.5,
        125.08,
        180,
        {"1": NET_LED_MCU, "2": NET_LED_DIN1},
        ref_at=(0, -1.75, 180),
    )

    # 6. Mode Tactile Switch (SW1) shifted slightly up to give generous clearance above H1
    add_fp(
        r"Button_Switch_THT.pretty\SW_PUSH_6mm.kicad_mod",
        "Button_Switch_THT:SW_PUSH_6mm",
        "SW1",
        "MODE",
        104.5,
        118.5,
        0,
        {"1": NET_BTN, "2": NET_GND},
        ref_at=(3.25, -2.3, 0),
    )

    # 7. Power Screw Terminal (J1), P-MOSFET Reverse-Polarity Protection (Q1), Bulk Cap (C1)
    add_fp(
        r"TerminalBlock_Phoenix.pretty\TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal.kicad_mod",
        "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
        "J1",
        "5V_IN",
        122.46,
        144.0,
        0,
        {"1": NET_5V_RAW, "2": NET_GND},
        ref_at=(2.54, -8.3, 0),
        pad_thermal_widths={"2": 0.45},  # 1.5x thermal relief spoke width on J1 GND (0.30 -> 0.45 mm)
    )
    add_fp(
        r"Package_TO_SOT_SMD.pretty\SOT-23.kicad_mod",
        "Package_TO_SOT_SMD:SOT-23",
        "Q1",
        "AO3401A",
        116.5,
        143.0,
        0,
        {"1": NET_GND, "2": NET_5V, "3": NET_5V_RAW},
        ref_at=(0, -2.5, 0),
    )
    add_fp(
        r"Capacitor_THT.pretty\CP_Radial_D6.3mm_P2.50mm.kicad_mod",
        "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm",
        "C1",
        "100uF/16V",
        133.5,
        143.5,
        0,
        {"1": NET_5V, "2": NET_GND},
        ref_at=(1.25, -4.3, 0),
    )

    # 8. AVR 6-pin ISP Header (J2) & 3-pin DOUT Expansion Header (J3, shifted slightly up above H2)
    add_fp(
        r"Connector_PinHeader_2.54mm.pretty\PinHeader_2x03_P2.54mm_Vertical.kicad_mod",
        "Connector_PinHeader_2.54mm:PinHeader_2x03_P2.54mm_Vertical",
        "J2",
        "AVR-ISP-6",
        134.5,
        121.0,
        0,
        {
            "1": NET_MISO,
            "2": NET_5V,
            "3": NET_SCK,
            "4": NET_MOSI,
            "5": NET_RESET,
            "6": NET_GND,
        },
        ref_at=(1.27, -2.6, 0),
    )
    add_fp(
        r"Connector_PinHeader_2.54mm.pretty\PinHeader_1x03_P2.54mm_Vertical.kicad_mod",
        "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
        "J3",
        "LED_EXT",
        144.5,
        118.5,
        0,
        {"1": NET_5V, "2": NET_LED_DOUT, "3": NET_GND},
        ref_at=(0, -2.4, 0),
    )

    def P(ref: str, num: str, idx: int = 0) -> tuple[float, float]:
        return pads[ref][num][idx]

    # =========================================================================
    # ROUTING
    # =========================================================================
    tracks: list[list] = []
    vias: list[list] = []

    W_SIG = 0.3
    W_PWR = 0.8
    W_TRUNK = 1.0

    # --- A. Signal Traces ---
    # 1. /LED_MCU: U1.3 -> R2.1 (R2 is rot=180 so Pad 1 faces right)
    tracks.extend(make_polyline([P("U1", "3"), P("R2", "1")], W_SIG, "F.Cu", NET_LED_MCU[0], "led-mcu"))

    # 2. /LED_DIN1: R2.2 -> up x=113.5 -> D1.4 (DIN) on F.Cu
    tracks.extend(
        make_polyline(
            [
                P("R2", "2"),
                (113.5, P("R2", "2")[1]),
                (113.5, P("D1", "4")[1]),
                P("D1", "4"),
            ],
            W_SIG,
            "F.Cu",
            NET_LED_DIN1[0],
            "led-din1",
        )
    )

    # 3. /LED_D1_D2: D1.2 -> outer left edge x=101.8 -> D2.4
    tracks.extend(
        make_polyline(
            [
                P("D1", "2"),
                (101.8, P("D1", "2")[1]),
                (101.8, P("D2", "4")[1]),
                P("D2", "4"),
            ],
            W_SIG,
            "F.Cu",
            NET_LED_12[0],
            "led-12",
        )
    )

    # 4. /LED_D2_D3: D2.2 -> exact 45-deg rise to y=135.6 -> 45-deg drop to D3.4
    tracks.extend(
        make_polyline(
            [
                P("D2", "2"),
                (111.5, P("D2", "2")[1]),
                (117.75, 135.6),
                (138.8, 135.6),
                (138.8, 142.9),
                P("D3", "4"),
            ],
            W_SIG,
            "F.Cu",
            NET_LED_23[0],
            "led-23",
            chamfer=1.2,
        )
    )

    # 5. /LED_D3_D4: D3.2 -> outer right edge x=148.2 -> D4.4
    tracks.extend(
        make_polyline(
            [
                P("D3", "2"),
                (148.2, P("D3", "2")[1]),
                (148.2, P("D4", "4")[1]),
                P("D4", "4"),
            ],
            W_SIG,
            "F.Cu",
            NET_LED_34[0],
            "led-34",
        )
    )

    # 6. /LED_DOUT: D4.2 -> down x=140.2 -> J3.2
    tracks.extend(
        make_polyline(
            [
                P("D4", "2"),
                (140.2, P("D4", "2")[1]),
                (140.2, P("J3", "2")[1]),
                P("J3", "2"),
            ],
            W_SIG,
            "F.Cu",
            NET_LED_DOUT[0],
            "led-dout",
        )
    )

    # 7. /BTN: R3.2 -> U1.2 (F.Cu), SW1.1a -> SW1.1b -> U1.2 (B.Cu, zero vias)
    tracks.extend(
        make_polyline(
            [P("R3", "2"), (119.5, P("R3", "2")[1]), (120.54, P("U1", "2")[1]), P("U1", "2")],
            W_SIG,
            "F.Cu",
            NET_BTN[0],
            "btn-r3",
        )
    )
    tracks.extend(
        make_polyline(
            [
                P("SW1", "1", 0),
                P("SW1", "1", 1),
                (115.0, P("SW1", "1", 1)[1]),
                (119.04, P("U1", "2")[1]),
                P("U1", "2"),
            ],
            W_SIG,
            "B.Cu",
            NET_BTN[0],
            "btn-sw",
        )
    )

    # 8. /RESET: R1.2 -> U1.1 -> center of U1 -> J2.5 (F.Cu)
    tracks.extend(
        make_polyline(
            [
                P("R1", "2"),
                (119.19, P("R1", "2")[1]),
                P("U1", "1"),
                (123.5, P("U1", "1")[1]),
                (125.0, 121.5),
                (125.0, 126.35),
                (134.23, 126.35),
                P("J2", "5"),
            ],
            W_SIG,
            "F.Cu",
            NET_RESET[0],
            "reset",
        )
    )

    # 9. /SCK: U1.7 -> J2.3 (F.Cu)
    tracks.extend(
        make_polyline([P("U1", "7"), (133.5, P("U1", "7")[1]), P("J2", "3")], W_SIG, "F.Cu", NET_SCK[0], "sck")
    )

    # 10. /MISO: U1.6 -> J2.1 (B.Cu, zero vias)
    tracks.extend(
        make_polyline(
            [P("U1", "6"), (131.6, P("U1", "6")[1]), (131.6, P("J2", "1")[1]), P("J2", "1")],
            W_SIG,
            "B.Cu",
            NET_MISO[0],
            "miso",
        )
    )

    # 11. /MOSI: U1.5 -> J2.4 (B.Cu, zero vias)
    tracks.extend(
        make_polyline(
            [
                P("U1", "5"),
                (131.0, P("U1", "5")[1]),
                (132.5, 129.2),
                (139.2, 129.2),
                (139.2, P("J2", "4")[1]),
                P("J2", "4"),
            ],
            W_SIG,
            "B.Cu",
            NET_MOSI[0],
            "mosi",
        )
    )

    # --- B. Reverse-Polarity Protection (/5V_RAW -> Q1 -> +5V) & High-Current Power Bus ---
    # 1. /5V_RAW: J1.1 (122.46, 144.0) -> exact 45-deg rise -> Q1.3 (117.4375, 143.0) at 2.0 mm width + smooth pad neck
    tracks.extend(
        make_polyline(
            [P("J1", "1"), (119.5, 144.0), (118.5, 143.0), (118.0, 143.0)],
            2.0,
            "F.Cu",
            NET_5V_RAW[0],
            "5v-raw-bar",
            chamfer=0,
        )
    )
    tracks.extend(make_polyline([(118.0, 143.0), P("Q1", "3")], 0.6, "F.Cu", NET_5V_RAW[0], "5v-raw-pad", chamfer=0))

    # 2. Q1.2 (Source, +5V) -> 4 parallel vias in an inverted-T (⊥) layout:
    #    Top stem: (115.5625, 146.2), Bottom row: (113.9625, 147.8), (115.5625, 147.8), (117.1625, 147.8)
    #    Front copper (F.Cu) uses a solid filled triangle zone + internal copper bridges; B.Cu uses 1.0 mm inverted-T trunk
    via_5v_q1a = (115.5625, 146.2)
    via_5v_q1c = (113.9625, 147.8)
    via_5v_q1m = (115.5625, 147.8)
    via_5v_q1b = (117.1625, 147.8)
    vias.append(make_via(via_5v_q1a, NET_5V[0], "5v-q1a", size=0.8, drill=0.4))
    vias.append(make_via(via_5v_q1c, NET_5V[0], "5v-q1c", size=0.8, drill=0.4))
    vias.append(make_via(via_5v_q1m, NET_5V[0], "5v-q1m", size=0.8, drill=0.4))
    vias.append(make_via(via_5v_q1b, NET_5V[0], "5v-q1b", size=0.8, drill=0.4))
    # F.Cu 2.0 mm wide feed from Q1.2 into the solid triangular +5V copper pour + triangle outline ribs
    tracks.extend(make_polyline([P("Q1", "2"), (115.5625, 144.6)], 1.0, "F.Cu", NET_5V[0], "5v-q1-fpad", chamfer=0))
    tracks.extend(make_polyline([(115.5625, 144.6), via_5v_q1a], 2.0, "F.Cu", NET_5V[0], "5v-q1-f0", chamfer=0))
    tracks.extend(
        make_polyline([via_5v_q1c, via_5v_q1a, via_5v_q1b], W_TRUNK, "F.Cu", NET_5V[0], "5v-q1-f1", chamfer=0)
    )
    tracks.extend(
        make_polyline([via_5v_q1c, via_5v_q1m, via_5v_q1b], W_TRUNK, "F.Cu", NET_5V[0], "5v-q1-f2", chamfer=0)
    )
    # B.Cu clean inverted-T (⊥) 1.0 mm bus tying all 4 vias into the power trunks
    tracks.extend(
        make_polyline([via_5v_q1c, via_5v_q1m, via_5v_q1b], W_TRUNK, "B.Cu", NET_5V[0], "5v-q1-bh", chamfer=0)
    )
    tracks.extend(
        make_polyline([via_5v_q1m, via_5v_q1a], W_TRUNK, "B.Cu", NET_5V[0], "5v-q1-bv", chamfer=0)
    )

    # Feed D2.1 + C4.1 from via_5v_q1c on B.Cu (exact 45-deg) -> via_5v_d2 -> F.Cu into D2.1 -> center of D2 -> C4.1
    via_5v_d2 = (111.3125, 145.15)
    vias.append(make_via(via_5v_d2, NET_5V[0], "5v-d2", size=0.8, drill=0.4))
    tracks.extend(
        make_polyline(
            [via_5v_q1c, via_5v_d2],
            W_PWR,
            "B.Cu",
            NET_5V[0],
            "5v-q1-d2-b",
            chamfer=0,
        )
    )
    tracks.extend(make_polyline([via_5v_d2, P("D2", "1")], W_PWR, "F.Cu", NET_5V[0], "5v-d2-pad"))
    tracks.extend(
        make_polyline(
            [P("D2", "1"), (106.5, P("D2", "1")[1]), (106.5, 139.45), P("C4", "1")],
            0.4,
            "F.Cu",
            NET_5V[0],
            "5v-c4",
            chamfer=0.8,
        )
    )

    # Feed C1.1 (1.0 mm trunk) & D3.1/C5.1 (0.8 mm branch) from via_5v_q1b along bottom (y=147.8) on B.Cu
    # Align via_5v_d3 directly under D3.1 (x=145.95) for a straight vertical F.Cu entry into D3.1
    via_5v_d3 = (P("D3", "1")[0], 147.8)
    vias.append(make_via(via_5v_d3, NET_5V[0], "5v-d3", size=0.8, drill=0.4))
    tracks.extend(
        make_polyline(
            [via_5v_q1b, (133.5, 147.8)],
            W_TRUNK,
            "B.Cu",
            NET_5V[0],
            "5v-q1-c1-bus",
            chamfer=0,
        )
    )
    tracks.extend(
        make_polyline(
            [(132.5, 147.8), (133.5, 146.8), P("C1", "1")],
            W_TRUNK,
            "B.Cu",
            NET_5V[0],
            "5v-c1-branch",
            chamfer=0,
        )
    )
    tracks.extend(
        make_polyline(
            [(133.5, 147.8), via_5v_d3],
            W_PWR,
            "B.Cu",
            NET_5V[0],
            "5v-c1-d3-b",
            chamfer=0,
        )
    )
    tracks.extend(
        make_polyline(
            [via_5v_d3, P("D3", "1")],
            W_PWR,
            "F.Cu",
            NET_5V[0],
            "5v-d3-pad",
            chamfer=0,
        )
    )
    # Route D3.1 -> C5.1 cleanly up center of D3 (x=143.5) on F.Cu
    tracks.extend(
        make_polyline(
            [P("D3", "1"), (143.5, P("D3", "1")[1]), (143.5, 138.45), P("C5", "1")],
            0.4,
            "F.Cu",
            NET_5V[0],
            "5v-c5",
            chamfer=0.8,
        )
    )

    # Vertical +5V 1.0 mm main trunk on B.Cu from via_5v_q1a up to U1.8 (exact 45-deg diagonal & chamfered top bend)
    tracks.extend(
        make_polyline(
            [
                via_5v_q1a,
                (115.5625, 138.8975),
                (125.0, 129.46),
                (125.0, 120.0),
                P("U1", "8"),
            ],
            W_TRUNK,
            "B.Cu",
            NET_5V[0],
            "5v-q1-u1-b",
            chamfer=1.2,
        )
    )

    # Top-half +5V distribution on F.Cu from U1.8 with clean 45-deg Y-splits (zero 90-deg bends!)
    # Main 1.0 mm trunk: U1.8 -> (128.81, 118.5) -> 45-deg right -> (129.81, 117.5) -> (136.04, 117.5) -> 45-deg down -> J2.2
    tracks.extend(
        make_polyline(
            [
                P("U1", "8"),
                (128.81, 118.5),
                (129.81, 117.5),
                (136.04, 117.5),
                (137.04, 118.5),
                P("J2", "2"),
            ],
            W_TRUNK,
            "F.Cu",
            NET_5V[0],
            "5v-u1-j2",
            chamfer=0,
        )
    )
    # Left branch U1.8 -> C2.1 at 1.0 mm (matching U1 -> J2 width), then 0.6 mm from C2.1 -> R1.1 -> R3.1
    tracks.extend(
        make_polyline(
            [
                (128.81, 118.5),
                (127.81, 117.5),
                (124.05, 117.5),
                P("C2", "1"),
            ],
            W_TRUNK,
            "F.Cu",
            NET_5V[0],
            "5v-u1-c2",
            chamfer=0.9,
        )
    )
    tracks.extend(
        make_polyline(
            [
                P("C2", "1"),
                (116.5875, P("C2", "1")[1]),
                (115.5875, P("C2", "1")[1] + 1.0),
                P("R1", "1"),
                P("R3", "1"),
            ],
            0.6,
            "F.Cu",
            NET_5V[0],
            "5v-c2-r1r3",
            chamfer=0,
        )
    )
    # Upper-left branch to D1.1 & C3.1: 45-deg Y-split up from (116.5875, 114.5) -> (115.5875, 113.5) -> chamfered bends to D1.1 -> C3.1
    tracks.extend(
        make_polyline(
            [
                (116.5875, P("C2", "1")[1]),
                (115.5875, P("C2", "1")[1] - 1.0),
                (115.5875, 102.0),
                (104.05, 102.0),
                P("D1", "1"),
            ],
            0.5,
            "F.Cu",
            NET_5V[0],
            "5v-d1",
            chamfer=1.2,
        )
    )
    tracks.extend(
        make_polyline(
            [
                P("D1", "1"),
                (106.5, P("D1", "1")[1]),
                (106.5, 111.55),
                P("C3", "1"),
            ],
            0.5,
            "F.Cu",
            NET_5V[0],
            "5v-c3",
            chamfer=0.8,
        )
    )
    # J2.2 (137.04, 121.0) -> J3.1 (144.5, 118.5) on B.Cu (1.0 mm main trunk, exact 45-deg)
    tracks.extend(
        make_polyline(
            [P("J2", "2"), (139.54, P("J3", "1")[1]), P("J3", "1")],
            W_TRUNK,
            "B.Cu",
            NET_5V[0],
            "5v-j2-j3-b",
            chamfer=0,
        )
    )
    # Upper-right branch to D4.1 & C6.1: straight up x=137.04 -> clean 45-deg entry horizontally into D4.1 (no 180-deg loop!)
    tracks.extend(
        make_polyline(
            [
                (136.04, 117.5),
                (137.04, 116.5),
                (137.04, P("D4", "1")[1] + 2.0),
                (139.04, P("D4", "1")[1]),
                P("D4", "1"),
            ],
            0.5,
            "F.Cu",
            NET_5V[0],
            "5v-d4",
            chamfer=0,
        )
    )
    tracks.extend(
        make_polyline(
            [
                P("D4", "1"),
                (143.5, P("D4", "1")[1]),
                (143.5, 110.55),
                P("C6", "1"),
            ],
            0.5,
            "F.Cu",
            NET_5V[0],
            "5v-c6",
            chamfer=0.8,
        )
    )

    # --- C. SMD Ground Drops (short F.Cu stub + GND via straight into B.Cu GND plane) ---
    # Q1.1 (Gate, GND) at 1.0 mm width with smooth 0.6 mm neck right at SOT-23 pad
    tracks.extend(make_polyline([P("Q1", "1"), (115.0, P("Q1", "1")[1])], 0.6, "F.Cu", NET_GND[0], "q1-gnd-pad", chamfer=0))
    tracks.extend(make_polyline([(115.0, P("Q1", "1")[1]), (113.6, P("Q1", "1")[1])], 1.0, "F.Cu", NET_GND[0], "q1-gnd-bar", chamfer=0))
    vias.append(make_via((113.6, P("Q1", "1")[1]), NET_GND[0], "q1-gnd", size=0.8, drill=0.4))

    gnd_drops = [
        ("d1-gnd", P("D1", "3"), (109.2, 109.8)),
        ("c3-gnd", P("C3", "2"), (109.2, 112.0)),
        ("d2-gnd", P("D2", "3"), (104.05, 140.0)),
        ("c4-gnd", P("C4", "2"), (104.05, 138.0)),
        ("d3-gnd", P("D3", "3"), (141.05, 140.0)),
        ("c5-gnd", P("C5", "2"), (141.05, 138.0)),
        ("d4-gnd", P("D4", "3"), (146.5, 110.0)),
        ("c6-gnd", P("C6", "2"), (146.5, 112.0)),
        ("c2-gnd", P("C2", "2"), (127.5, 114.5)),
    ]
    for tag, pad_pt, via_pt in gnd_drops:
        tracks.extend(make_polyline([pad_pt, via_pt], 0.4, "F.Cu", NET_GND[0], tag))
        vias.append(make_via(via_pt, NET_GND[0], tag, size=0.7, drill=0.35))

    # --- D. GND Stitching Vias (24 evenly distributed vias tying F.Cu and B.Cu GND copper pours) ---
    stitch_pts = [
        # Top perimeter & center-top
        ("stitch-t1", (119.5, 102.0)),
        ("stitch-t2", (125.0, 102.0)),
        ("stitch-t3", (130.5, 102.0)),
        ("stitch-t4", (134.5, 104.5)),
        ("stitch-tc1", (119.5, 108.5)),
        ("stitch-tc2", (125.0, 109.5)),
        ("stitch-tc3", (130.5, 108.5)),
        ("stitch-tc4", (118.5, 112.0)),
        ("stitch-tc5", (134.0, 112.0)),
        # Upper-left & upper-right wings
        ("stitch-tl1", (104.5, 114.5)),
        ("stitch-tl2", (110.5, 114.5)),
        ("stitch-tr1", (138.6, 114.5)),
        ("stitch-tr2", (145.5, 114.5)),
        # Middle band (around U1 / J2 / H1 / H2)
        ("stitch-ml1", (112.5, 128.5)),
        ("stitch-ml2", (112.5, 134.0)),
        ("stitch-mc1", (119.0, 132.0)),
        ("stitch-mc2", (123.5, 134.0)),
        ("stitch-mc3", (128.0, 133.0)),
        ("stitch-mc4", (132.5, 132.5)),
        ("stitch-mr1", (136.5, 134.0)),
        # Lower band (around C4 / Q1 / J1 / C1 / C5)
        ("stitch-bl1", (103.5, 136.5)),
        ("stitch-bl2", (111.0, 138.5)),
        ("stitch-bm1", (119.0, 138.0)),
        ("stitch-br1", (135.5, 138.0)),
        ("stitch-br2", (146.5, 136.8)),
    ]
    for tag, pt in stitch_pts:
        vias.append(make_via(pt, NET_GND[0], tag, size=0.7, drill=0.35))

    # =========================================================================
    # ROUNDED BOARD OUTLINE (R3.0 mm), SILKSCREEN & F.Cu + B.Cu GND ZONES
    # =========================================================================
    board_outline = make_rounded_board_outline(100.0, 100.0, 150.0, 150.0, r=3.0)

    silks = [
        make_silk_text("ATtiny85 4xWS2812B", 125.0, 104.2, size=1.3, thickness=0.22),
        make_silk_text("Rev 1.1", 125.0, 107.2, size=1.0, thickness=0.18),
        make_silk_text("+5V", 122.46, 137.4, size=0.95, thickness=0.16),
        make_silk_text("GND", 127.54, 137.4, size=0.95, thickness=0.16),
        make_silk_text("ISP", 135.77, 130.0, size=0.9, thickness=0.15),
        make_silk_text("5V", 147.2, 118.5, size=0.8, thickness=0.15),
        make_silk_text("DO", 147.2, 121.04, size=0.8, thickness=0.15),
        make_silk_text("GD", 147.2, 123.58, size=0.8, thickness=0.15),
        make_silk_text("MODE", 107.75, 126.3, size=0.9, thickness=0.15),
    ]

    def make_gnd_zone(layer: str, tag: str) -> list:
        return [
            Symbol("zone"),
            [Symbol("net"), NET_GND[0]],
            [Symbol("net_name"), NET_GND[1]],
            [Symbol("layer"), layer],
            [Symbol("uuid"), new_uuid(f"zone-gnd-{tag}")],
            [Symbol("hatch"), Symbol("edge"), 0.5],
            [Symbol("connect_pads"), [Symbol("clearance"), 0.25]],
            [Symbol("min_thickness"), 0.2],
            [Symbol("filled_areas_thickness"), Symbol("no")],
            [
                Symbol("fill"),
                [Symbol("thermal_gap"), 0.3],
                [Symbol("thermal_bridge_width"), 0.3],
                [Symbol("island_removal_mode"), 1],
            ],
            [
                Symbol("polygon"),
                [
                    Symbol("pts"),
                    [Symbol("xy"), 100.4, 100.4],
                    [Symbol("xy"), 149.6, 100.4],
                    [Symbol("xy"), 149.6, 149.6],
                    [Symbol("xy"), 100.4, 149.6],
                ],
            ],
        ]

    def make_keepout_circle(cx: float, cy: float, r: float, tag: str, sides: int = 32) -> list:
        pts: list = [Symbol("pts")]
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            pts.append([Symbol("xy"), round(cx + r * math.cos(ang), 4), round(cy + r * math.sin(ang), 4)])
        return [
            Symbol("zone"),
            [Symbol("net"), 0],
            [Symbol("net_name"), ""],
            [Symbol("layers"), "F.Cu", "B.Cu"],
            [Symbol("uuid"), new_uuid(f"keepout-{tag}")],
            [Symbol("hatch"), Symbol("edge"), 0.5],
            [Symbol("connect_pads"), [Symbol("clearance"), 0]],
            [Symbol("min_thickness"), 0.25],
            [Symbol("filled_areas_thickness"), Symbol("no")],
            [
                Symbol("keepout"),
                [Symbol("tracks"), Symbol("not_allowed")],
                [Symbol("vias"), Symbol("not_allowed")],
                [Symbol("pads"), Symbol("allowed")],
                [Symbol("copperpour"), Symbol("not_allowed")],
                [Symbol("footprints"), Symbol("allowed")],
            ],
            [Symbol("fill"), [Symbol("thermal_gap"), 0.5], [Symbol("thermal_bridge_width"), 0.5]],
            [Symbol("polygon"), pts],
        ]

    # Solid F.Cu triangular +5V copper pour covering the 4 inverted-T vias under Q1 (priority 1 > GND pour priority 0)
    q1_5v_tri_zone = [
        Symbol("zone"),
        [Symbol("net"), NET_5V[0]],
        [Symbol("net_name"), NET_5V[1]],
        [Symbol("layer"), "F.Cu"],
        [Symbol("uuid"), new_uuid("zone-5v-q1-tri")],
        [Symbol("priority"), 1],
        [Symbol("hatch"), Symbol("edge"), 0.5],
        [Symbol("connect_pads"), Symbol("yes"), [Symbol("clearance"), 0.25]],
        [Symbol("min_thickness"), 0.2],
        [Symbol("filled_areas_thickness"), Symbol("no")],
        [
            Symbol("fill"),
            [Symbol("thermal_gap"), 0.3],
            [Symbol("thermal_bridge_width"), 0.3],
        ],
        [
            Symbol("polygon"),
            [
                Symbol("pts"),
                [Symbol("xy"), 115.26, 145.6],
                [Symbol("xy"), 115.86, 145.6],
                [Symbol("xy"), 117.76, 147.5],
                [Symbol("xy"), 117.76, 148.3],
                [Symbol("xy"), 113.36, 148.3],
                [Symbol("xy"), 113.36, 147.5],
            ],
        ],
    ]

    # F.Cu copper-pour keepout over Q1's footprint area (prevents GND pour inside SOT-23 courtyard)
    q1_pour_keepout = [
        Symbol("zone"),
        [Symbol("net"), 0],
        [Symbol("net_name"), ""],
        [Symbol("layer"), "F.Cu"],
        [Symbol("uuid"), new_uuid("keepout-q1-fcu")],
        [Symbol("hatch"), Symbol("edge"), 0.5],
        [Symbol("connect_pads"), [Symbol("clearance"), 0]],
        [Symbol("min_thickness"), 0.25],
        [Symbol("filled_areas_thickness"), Symbol("no")],
        [
            Symbol("keepout"),
            [Symbol("tracks"), Symbol("allowed")],
            [Symbol("vias"), Symbol("allowed")],
            [Symbol("pads"), Symbol("allowed")],
            [Symbol("copperpour"), Symbol("not_allowed")],
            [Symbol("footprints"), Symbol("allowed")],
        ],
        [Symbol("fill"), [Symbol("thermal_gap"), 0.5], [Symbol("thermal_bridge_width"), 0.5]],
        [
            Symbol("polygon"),
            [
                Symbol("pts"),
                [Symbol("xy"), 114.55, 141.30],
                [Symbol("xy"), 118.45, 141.30],
                [Symbol("xy"), 118.45, 144.70],
                [Symbol("xy"), 114.55, 144.70],
            ],
        ],
    ]

    gnd_zones = [
        q1_5v_tri_zone,
        make_gnd_zone("F.Cu", "fcu"),
        make_gnd_zone("B.Cu", "bcu"),
        q1_pour_keepout,
        # Circular Ø7.0 mm (R=3.5 mm) copper-pour & trace keepout around M3 holes H1 & H2
        make_keepout_circle(106.5, 131.5, 3.5, "h1-m3"),
        make_keepout_circle(143.5, 131.5, 3.5, "h2-m3"),
    ]

    pcb = [
        Symbol("kicad_pcb"),
        [Symbol("version"), 20241229],
        [Symbol("generator"), "pcbnew"],
        [Symbol("generator_version"), "9.0"],
        [Symbol("general"), [Symbol("thickness"), 1.6], [Symbol("legacy_teardrops"), Symbol("no")]],
        [Symbol("paper"), "A4"],
        [
            Symbol("title_block"),
            [Symbol("title"), "ATtiny85 4x WS2812B Corner LED Controller"],
            [Symbol("date"), "2026-12-03"],
            [Symbol("rev"), "1.1"],
        ],
        layers,
        [
            Symbol("setup"),
            [Symbol("pad_to_mask_clearance"), 0],
            [Symbol("allow_soldermask_bridges_in_footprints"), Symbol("no")],
        ],
        *[[Symbol("net"), nid, nname] for nid, nname in all_nets],
        *fps,
        *board_outline,
        *silks,
        *tracks,
        *vias,
        *gnd_zones,
    ]
    return pcb


def build_project() -> dict:
    return {
        "board": {
            "design_settings": {
                "rules": {
                    "min_clearance": 0.2,
                    "min_track_width": 0.2,
                    "min_via_diameter": 0.6,
                    "min_via_annular_width": 0.15,
                    "min_copper_edge_clearance": 0.4,
                    "min_silk_clearance": 0.12,
                }
            }
        },
        "meta": {"filename": f"{PROJ_NAME}.kicad_pro", "version": 1},
        "net_settings": {
            "classes": [
                {
                    "clearance": 0.2,
                    "name": "Default",
                    "track_width": 0.3,
                    "via_diameter": 0.7,
                    "via_drill": 0.35,
                }
            ]
        },
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pro_path = OUT_DIR / f"{PROJ_NAME}.kicad_pro"
    sch_path = OUT_DIR / f"{PROJ_NAME}.kicad_sch"
    pcb_path = OUT_DIR / f"{PROJ_NAME}.kicad_pcb"

    pro_path.write_text(json.dumps(build_project(), indent=2), encoding="utf-8")
    sch_path.write_text(sexpdata.dumps(build_schematic()), encoding="utf-8")
    pcb_path.write_text(sexpdata.dumps(build_pcb()), encoding="utf-8")

    print("Generated Rev 1.1 project files:")
    print(" ", pro_path)
    print(" ", sch_path)
    print(" ", pcb_path)


if __name__ == "__main__":
    main()
