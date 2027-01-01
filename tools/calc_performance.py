#!/usr/bin/env python3
"""Calculated mute depth, insertion loss, LED current, and supply current.

These are circuit calculations from datasheet limits. They are not measurements.
"""

from __future__ import annotations

import math

# Passive mute network
C_EACH = 22000e-6
C_TOL = 0.20
RON_MAX_EACH = 0.10  # GAQY212G2S max at 5 mA
RON_TYP_EACH = 0.068
N_RELAY = 2
ESR_EACH = 0.011  # NCC ESMH630VSN223, 11 mOhm at 120 Hz, used as a stated allowance
R_CHARGE = 22000.0
COUT_EACH = 155e-12  # GAQY212G2S output capacitance, datasheet typical
COUT_OLD_EACH = 150e-12  # AQY212G2S output capacitance at 0 V, datasheet curve

# Active nulling, worst-case allowances used in the published depth
C_SENSE = 100e-12
R_SENSE = 10e6
R_IN = 1000.0
C_FB = 22e-12
R_ZERO = 4700.0
GBW_ALLOW = 7.0e6  # 70% of the 10 MHz typical TLV9062S gain-bandwidth
C_DRIVE_EACH = 100e-6
C_DRIVE_TOL = 0.20
ESR_DRIVE_EACH = 0.050  # allowance above the 30 mOhm, 100 kHz polymer maximum
R_DRIVE = 1.0
N_DRIVE_PAIRS = 1  # one back-to-back pair per pin

# LED driver
R_LED = 220.0
R_LED_TOL = 0.01
VF_5MA = 1.14
VF_MAX = 1.50


def series_equiv_c(scale: float) -> float:
    # Two capacitors in series, two such pairs in parallel.
    return C_EACH * scale


def passive_shunt(freq: float, ron: float, c_scale: float, esr: float) -> complex:
    c = series_equiv_c(c_scale)
    xc = 1.0 / (2.0 * math.pi * freq * c)
    z_shunt = ron + complex(esr, -xc)
    return 1.0 / (1.0 / z_shunt + 1.0 / R_CHARGE)


def mute_depth_db(freq: float, rs: float, ron: float, c_scale: float, esr: float) -> float:
    z_shunt = passive_shunt(freq, ron, c_scale, esr)
    atten = abs(z_shunt) / abs(rs + z_shunt)
    return 20.0 * math.log10(atten)


def nulling_depth_db(freq: float, rs: float, ron: float, c_scale: float, esr: float) -> float:
    """Differential residual after the passive shunt and the pin-voltage nulling loop."""
    z_passive = passive_shunt(freq, ron, c_scale, esr)
    w = 2.0 * math.pi * freq
    z_sense = 1.0 / (1j * w * C_SENSE)
    sense = abs(R_SENSE / (R_SENSE + z_sense))
    z_fb = R_ZERO + 1.0 / (1j * w * C_FB)
    gain = min(abs(z_fb / R_IN), GBW_ALLOW / freq)
    # Back-to-back pair: two capacitors in series. Worst case uses -20% and the ESR allowance.
    c_leg = (C_DRIVE_EACH * (1.0 - C_DRIVE_TOL) / 2.0) * N_DRIVE_PAIRS
    esr_leg = (2.0 * ESR_DRIVE_EACH) / N_DRIVE_PAIRS
    z_leg = R_DRIVE + esr_leg + 1.0 / (1j * w * c_leg)
    # Each pin is driven toward AC zero, so the differential drive impedance is two legs.
    z_diff = 2.0 * abs(z_leg)
    gm = (sense * gain) / z_diff
    z_total = 1.0 / (1.0 / z_passive + gm)
    atten = abs(z_total) / abs(rs + z_total)
    return 20.0 * math.log10(atten)


def insertion_loss_db(rs: float, rload: float, yshunt: complex | float) -> float:
    def gain(ysh: complex | float) -> float:
        rl = rload if ysh == 0 else 1.0 / (1.0 / rload + ysh)
        return abs(rl / (rs + rl))

    return 20.0 * math.log10(gain(yshunt) / gain(0))


def unmuted_admittance(freq: float, cout_each: float, n_cout: int, sense: bool) -> complex:
    y = 1.0 / R_CHARGE
    y += 1j * 2.0 * math.pi * freq * cout_each * n_cout
    if sense:
        # Each pin has 100 pF to the VMID bias node. Differential capacitance is half of one capacitor.
        y += 1j * 2.0 * math.pi * freq * (C_SENSE / 2.0)
    return y


def led_current(v_logic: float, vbe_q3: float, vbe_q2: float, vf: float, r: float) -> float:
    # Darlington follower. Base current is small, so the ramp stays near the logic high.
    v_drv = v_logic - vbe_q3 - vbe_q2
    return max(0.0, (v_drv - vf) / r)


def main() -> None:
    ron_max = RON_MAX_EACH / N_RELAY
    ron_typ = RON_TYP_EACH / N_RELAY
    esr = ESR_EACH  # two in series, two pairs in parallel: same as one capacitor ESR
    freqs = [20, 50, 100, 1000, 10000, 20000]

    print("CALCULATED, NOT MEASURED")
    print("PASSIVE MUTE DEPTH dB, worst case: GAQY Ron max 0.05 ohm parallel, C -20%, ESR 0.011 ohm")
    print("source_ohm " + " ".join(f"{f:>8}" for f in freqs))
    for rs in (150, 200, 300):
        vals = [mute_depth_db(f, rs, ron_max, 1.0 - C_TOL, esr) for f in freqs]
        print(f"{rs:10} " + " ".join(f"{v:8.2f}" for v in vals))

    print("NULLING MUTE DEPTH dB, worst case: 150 ohm source, sense 100 pF, GBW allowance 7 MHz,")
    print("drive pair 100 uF -20%, polymer ESR allowance 0.050 ohm each, drive resistor 1.0 ohm")
    print("source_ohm " + " ".join(f"{f:>8}" for f in freqs))
    worst = []
    for rs in (150, 200, 300):
        vals = [nulling_depth_db(f, rs, ron_max, 1.0 - C_TOL, esr) for f in freqs]
        print(f"{rs:10} " + " ".join(f"{v:8.2f}" for v in vals))
        if rs == 150:
            worst = vals
    print(
        f"REV C COMPARE 150 ohm worst: rev C 20 Hz -49.18 dB, 20 kHz -55.20 dB; "
        f"rev D 20 Hz {worst[0]:.2f} dB, 20 kHz {worst[-1]:.2f} dB"
    )
    print(
        "The -80 dB target is the calculated nulling depth. "
        "A passive shunt alone stays capacitor-limited near -50 dB at 20 Hz. "
        "Pins 2 and 3 stay wired, and the nulling capacitors block phantom DC."
    )

    print("MUTE DEPTH dB, typical passive Ron 0.034 ohm, nominal C, nulling included")
    for rs in (150, 200, 300):
        vals = [nulling_depth_db(f, rs, ron_typ, 1.0, esr) for f in freqs]
        print(f"{rs:10} " + " ".join(f"{v:8.2f}" for v in vals))

    print(f"UNMUTED SHUNT, 22 kohm only, no phantom tap: {R_CHARGE:.0f} ohm")
    print("INSERTION LOSS dB, 22 kohm only, same method as rev C")
    for rs, rload, label in (
        (150, 1500, "150 ohm mic, 1.5 kohm preamp, 22 kohm only"),
        (200, 2000, "200 ohm mic, 2 kohm preamp, 22 kohm only"),
        (150, 10000, "150 ohm mic, 10 kohm preamp, 22 kohm only"),
    ):
        print(f"  {label}: {insertion_loss_db(rs, rload, 1.0 / R_CHARGE):.3f}")
    print("INSERTION LOSS dB, 200 ohm mic, 2 kohm preamp, 22 kohm plus PhotoMOS Cout")
    for freq in (1000, 20000):
        old = insertion_loss_db(200, 2000, unmuted_admittance(freq, COUT_OLD_EACH, 2, False))
        new = insertion_loss_db(200, 2000, unmuted_admittance(freq, COUT_EACH, 2, True))
        print(f"  {freq} Hz: rev C Cout estimate {old:.3f} dB, rev D Cout and 100 pF sense {new:.3f} dB")
    print("REV C COMPARE insertion, 200 ohm mic, 2 kohm preamp: rev B phantom taps -0.197 dB, rev C 22 kohm only -0.071 dB")
    print("The published -0.07 dB figure is the 22 kohm load only. PhotoMOS Cout adds loss at 20 kHz on both rev C and rev D.")

    i_typ = led_current(4.95, 0.65, 0.70, VF_5MA, R_LED)
    i_min = led_current(4.70, 0.75, 0.80, VF_MAX, R_LED * (1.0 - R_LED_TOL))
    i_max = led_current(5.00, 0.60, 0.65, 1.05, R_LED * (1.0 + R_LED_TOL))
    print(f"LED CURRENT each PhotoMOS: typ {i_typ*1000:.2f} mA, min {i_min*1000:.2f} mA, high {i_max*1000:.2f} mA")
    print(f"LED CURRENT both PhotoMOS: typ {2*i_typ*1000:.2f} mA, min {2*i_min*1000:.2f} mA")

    # 5 V rail budget, calculated from resistor values and assumed LED drops.
    # Green LED KT-0603G Vf is taken as 2.7 V. TLV9062S max Iq is 0.8 mA per channel.
    i_pwr = (5.0 - 2.7) / 1000.0
    i_mute = (4.5 - 1.9) / 1000.0
    i_logic = 0.001
    i_pull = 5.0 / 10000.0
    i_amp = 0.0016
    i_vmid = 5.0 / 20000.0
    i_5v_muted = 2 * i_typ + i_pwr + i_mute + i_logic + i_pull + i_amp + i_vmid
    i_5v_open = i_pwr + i_logic + i_vmid
    print(f"5V CURRENT muted typ {i_5v_muted*1000:.2f} mA, unmuted idle {i_5v_open*1000:.2f} mA")

    # Zener clamp. BZX84-C13: 12.4 to 14.1 V at 5 mA, rdif max 30 ohm, SZ max 11 mV/K.
    vz_hot = 14.1 + 0.011 * (85 - 25)
    print(f"ZENER max at 5 mA and 85 C: {vz_hot:.2f} V")
    # 12 V is the specified maximum input. 15 V and 18 V are fault cases.
    # Load current falls if the regulator is unloaded; use 5 mA as the light-load case
    # because that lets PRE rise highest.
    muted_load = i_5v_muted
    for vin, iload in ((9.0, muted_load), (12.0, muted_load), (12.0, 0.005), (15.0, 0.005), (18.0, 0.005)):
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

    print("DC JACK: center negative. Pin 1 center is GND, pin 2 sleeve is positive. SS14 blocks a center-positive adapter.")
    print(f"BOARD 5V DEMAND muted {i_5v_muted*1000:.2f} mA, supplied by the DC jack")
    print("BOARD PHANTOM CURRENT: 0.00 mA steady state. Sense and drive capacitors block DC after they charge.")
    print("Mixer phantom passes straight through pin 2 and pin 3. Mute does not open that DC path.")
    print("NULLING LIMIT: calculated depth, not a measurement. Loop gain uses a 7 MHz bandwidth allowance.")


if __name__ == "__main__":
    main()
