#!/usr/bin/env python3
"""Calculated mute depth, insertion loss, LED current, and supply current.

These are circuit calculations from datasheet limits. They are not measurements.
"""

from __future__ import annotations

import cmath
import math

# Mute network
C_EACH = 22000e-6
C_TOL = 0.20
RON_MAX_EACH = 0.5
RON_TYP_EACH = 0.2
N_RELAY = 2
ESR_EACH = 0.011  # NCC ESMH630VSN223, 11 mOhm at 120 Hz, used as a stated allowance
R_CHARGE = 22000.0

# LED driver
R_LED = 220.0
R_LED_TOL = 0.01
VF_5MA = 1.14
VF_MAX = 1.50


def series_equiv_c(scale: float) -> float:
    # Two capacitors in series, two such pairs in parallel.
    return C_EACH * scale


def mute_depth_db(freq: float, rs: float, ron: float, c_scale: float, esr: float) -> float:
    c = series_equiv_c(c_scale)
    xc = 1.0 / (2.0 * math.pi * freq * c)
    z_c = complex(esr, -xc)
    # Unmuted charge resistor is shorted by the PhotoMOS. Residual path is Ron + capacitors.
    z_shunt = ron + z_c
    # Charge resistor stays in parallel with the closed PhotoMOS.
    z_shunt = 1.0 / (1.0 / z_shunt + 1.0 / R_CHARGE)
    atten = abs(z_shunt) / abs(rs + z_shunt)
    return 20.0 * math.log10(atten)


def insertion_loss_db(rs: float, rload: float, rshunt: float) -> float:
    def gain(shunt: float | None) -> float:
        rl = rload if shunt is None else 1.0 / (1.0 / rload + 1.0 / shunt)
        return rl / (rs + rl)

    return 20.0 * math.log10(gain(rshunt) / gain(None))


def led_current(v_logic: float, vbe_q3: float, vbe_q2: float, vf: float, r: float) -> float:
    # Darlington follower. Base current is small, so the ramp stays near the logic high.
    v_drv = v_logic - vbe_q3 - vbe_q2
    return max(0.0, (v_drv - vf) / r)


def main() -> None:
    ron_max = RON_MAX_EACH / N_RELAY
    ron_typ = RON_TYP_EACH / N_RELAY
    esr = ESR_EACH  # two in series, two pairs in parallel: same as one capacitor ESR
    freqs = [20, 50, 100, 1000, 10000, 20000]

    print("MUTE DEPTH dB, worst case: Ron max 0.25 ohm, C -20%, ESR 0.011 ohm")
    print("source_ohm " + " ".join(f"{f:>8}" for f in freqs))
    for rs in (150, 200, 300):
        vals = [mute_depth_db(f, rs, ron_max, 1.0 - C_TOL, esr) for f in freqs]
        print(f"{rs:10} " + " ".join(f"{v:8.2f}" for v in vals))

    print("MUTE DEPTH dB, typical Ron 0.10 ohm, nominal C")
    for rs in (150, 200, 300):
        vals = [mute_depth_db(f, rs, ron_typ, 1.0, esr) for f in freqs]
        print(f"{rs:10} " + " ".join(f"{v:8.2f}" for v in vals))

    # Unmuted shunt is 22 kohm in series with the capacitor pair. At 20 Hz the
    # worst-case capacitor reactance is well under 1 ohm, so the shunt is 22 kohm.
    r_phantom = 6800.0 * 2.0
    r_bias = 68000.0 * 2.0
    r_on_shunt = 1.0 / (1.0 / R_CHARGE + 1.0 / r_phantom + 1.0 / r_bias)
    print(f"UNMUTED SHUNT with phantom taps conducting: {r_on_shunt:.0f} ohm")
    print("INSERTION LOSS dB")
    for rs, rload, label in (
        (150, 1500, "150 ohm mic, 1.5 kohm preamp, phantom taps"),
        (200, 2000, "200 ohm mic, 2 kohm preamp, phantom taps"),
        (200, 2000, "200 ohm mic, 2 kohm preamp, 22 kohm only"),
        (150, 10000, "150 ohm mic, 10 kohm preamp, phantom taps"),
    ):
        shunt = R_CHARGE if "22 kohm only" in label else r_on_shunt
        print(f"  {label}: {insertion_loss_db(rs, rload, shunt):.3f}")

    i_typ = led_current(4.95, 0.65, 0.70, VF_5MA, R_LED)
    i_min = led_current(4.70, 0.75, 0.80, VF_MAX, R_LED * (1.0 - R_LED_TOL))
    i_max = led_current(5.00, 0.60, 0.65, 1.05, R_LED * (1.0 + R_LED_TOL))
    print(f"LED CURRENT each PhotoMOS: typ {i_typ*1000:.2f} mA, min {i_min*1000:.2f} mA, high {i_max*1000:.2f} mA")
    print(f"LED CURRENT both PhotoMOS: typ {2*i_typ*1000:.2f} mA, min {2*i_min*1000:.2f} mA")

    # 5 V rail budget, calculated from resistor values and assumed LED drops.
    i_pwr = (5.0 - 2.0) / 1000.0
    i_mute = (4.5 - 1.9) / 1000.0
    i_logic = 0.001
    i_pull = 5.0 / 10000.0
    i_5v_muted = 2 * i_typ + i_pwr + i_mute + i_logic + i_pull
    i_5v_open = i_pwr + i_logic
    print(f"5V CURRENT muted typ {i_5v_muted*1000:.2f} mA, unmuted idle {i_5v_open*1000:.2f} mA")

    # Zener clamp. BZX84-C13: 12.4 to 14.1 V at 5 mA, rdif max 30 ohm, SZ max 11 mV/K.
    vz_hot = 14.1 + 0.011 * (85 - 25)
    print(f"ZENER max at 5 mA and 85 C: {vz_hot:.2f} V")
    # 12 V is the specified maximum input. 15 V and 18 V are fault cases.
    # Load current falls if the regulator is unloaded; use 5 mA as the light-load case
    # because that lets PRE rise highest.
    for vin, iload in ((9.0, 0.030), (12.0, 0.030), (12.0, 0.005), (15.0, 0.005), (18.0, 0.005)):
        vf = 0.40
        rlim = 82.0
        v_open = vin - vf - iload * rlim * 1.01
        if v_open <= vz_hot:
            vz = v_open
            iz = 0.0
        else:
            # Vz = Vz0 + (Iz - 5 mA) * 30 ohm, Iz = (Vin - Vf - Vz) / R - Iload
            # Solve Vz.
            vz = vz_hot
            for _ in range(12):
                iz = max(0.0, (vin - vf - vz) / rlim - iload)
                vz = vz_hot + max(0.0, iz - 0.005) * 30.0
            iz = max(0.0, (vin - vf - vz) / rlim - iload)
        print(
            f"  DC {vin:.0f} V, load {iload*1000:.0f} mA: PRE {vz:.2f} V, "
            f"Iz {iz*1000:.1f} mA, Pz {vz*iz*1000:.0f} mW"
        )

    # Phantom source: 48 V through 6.81 kohm on each leg, board tap 6.8 kohm plus diode.
    # Report the current the board asks for, and a simple available-current estimate
    # for a dynamic microphone that draws no phantom current.
    print(f"BOARD 5V DEMAND muted {i_5v_muted*1000:.2f} mA")
    # Available phantom current if both pins are pulled down through the tap.
    # Pin voltage collapses as current rises. Solve roughly: each leg supplies I/2.
    # Vpin = 48 - (I/2)*6810. Tap needs Vpin > diode + drop on 6.8k + regulator headroom.
    # Headroom target PRE >= 5.7 V, emitter about PRE + 0.1*I, base 8.2, so emitter can sit near 7.4 V.
    for mic_ma, name in ((0.0, "dynamic mic 0 mA"), (4.0, "condenser mic 4 mA")):
        # Maximum board current before pin voltage falls to 9.0 V, leaving room for the tap.
        i_each_limit = (48.0 - 9.0) / 6810.0
        i_avail = max(0.0, 2 * i_each_limit - mic_ma / 1000.0)
        print(f"PHANTOM available to board, pins held at 9 V, {name}: {i_avail*1000:.2f} mA")
    print("PHANTOM current the muted board would draw from 5 V is the 5 V demand above;")
    print("the phantom tap cannot supply the muted LED current, so the DC jack is required.")


if __name__ == "__main__":
    main()
