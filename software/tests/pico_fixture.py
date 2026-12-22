"""Bench check for the Pico 'LB16 test pattern' 778-step firmware. Requires pyserial.

Run with python tests/pico_fixture.py OUTPUT_DIRECTORY from software/. The Pico
keeps its installed firmware. Only its documented speed keys are sent.
"""
import argparse
import json
import re
import sys
import time
from bisect import bisect_right
from itertools import accumulate
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from logicboole import board
from logicboole.capture import CHANNELS, Capture

STEPS = ("1 us", "200 ns", "80 ns", "40 ns")
FULL = 0xffff


def expected(bits):
    # The first line walks first, then each other line pulses eight times alongside it.
    words = [FULL] * 2 + [0] * 6
    for mask in bits:
        words += [mask] * 4
    words += [0] * 4 + [FULL] * 4
    for mask in bits:
        words += [FULL ^ mask] * 4
    words += [FULL] * 4 + [0] * 4
    for mask in bits[1:]:
        words += [bits[0] | mask, bits[0] | mask, 0, 0] * 8
    words += [0] * 4 + [FULL, FULL, 0, 0] * 32 + [0] * 4
    return words  # steps 768..775 carry the frame number, then two idle steps


def analyze(cap, step_ns, mapping=None):
    if cap.overflow or cap.stopped or cap.problems or cap.rate != 200e6:
        raise ValueError((cap.overflow, cap.stopped, cap.problems, cap.rate))
    starts = list(accumulate(cap.lengths, initial=0))
    values = cap.values
    nominal = step_ns / 5
    frames, errors, counters, periods = [], [], [], []
    # The Pico idles low between frames. Fit the step from the first transition
    # to the last falling edge of the 32 all-channel pulses (PIO divider rounding).
    for i, word in enumerate(values):
        if not i or not word or values[i-1] or cap.lengths[i-1] < 10000:
            continue
        start = starts[i]
        if start + 778 * nominal * 1.01 > cap.samples:
            continue
        end = bisect_right(starts, start + 767 * nominal)
        falls = [starts[j+1] for j in range(i, end) if values[j] == FULL and cap.lengths[j] >= nominal]
        if not falls:
            raise ValueError("No all-high pulse in frame")
        step = (falls[-1] - start) / 762
        if abs(step / nominal - 1) > .01:
            raise ValueError("Unexpected frame timing at sample %d" % start)
        periods.append(step * 5)
        def read(t):
            return values[bisect_right(starts, start + round(t * step)) - 1]
        walk = [read(10 + 4 * k) for k in range(16)]
        if mapping is None:
            if sorted(walk) != [1 << k for k in range(16)]:
                raise ValueError("Walking ones are not unique: %s" % walk)
            mapping = walk
        counter = read(772)
        counters.append(sum(1 << k for k, mask in enumerate(mapping) if counter & mask))
        # Check each plateau in its middle, away from the switching transient.
        reference = expected(mapping) + [counter] * 8 + [0] * 2
        for k, want in enumerate(reference):
            if k and want == reference[k-1]:
                continue
            last = k + 1
            while last < len(reference) and reference[last] == want:
                last += 1
            got = read((k + last) / 2)
            if got != want:
                errors.append([len(frames), k, want, got])
        frames.append(start)
    if len(frames) < 3:
        raise ValueError("Need at least three complete frames")
    if any((b - a) % 65536 != 1 for a, b in zip(counters, counters[1:])):
        raise ValueError("Missing or miswired frame counter: %s" % counters)
    short = {}
    for name, (_, edges) in zip(CHANNELS, cap.edges()):
        short[name] = sum(b - a <= 3 for a, b in zip(edges, edges[1:]))
    return mapping, dict(frames=len(frames), first=counters[0], last=counters[-1],
                         mean_step_ns=round(sum(periods) / len(periods), 3),
                         plateau_errors=len(errors), examples=errors[:5], pulses_le_15ns=short,
                         samples=cap.samples, thresholds=cap.thresholds, usb=cap.info.get("usb"))


def status(pico, key=b"?"):
    pico.reset_input_buffer()
    if key != b"?":
        pico.write(key)
        time.sleep(.04)
    pico.write(b"?")
    time.sleep(.12)
    lines = re.findall(rb"Logic Boole 16 test pattern: .*?step ([^,]+), 778 steps a frame, frame (\d+)",
                       pico.read_all())
    if not lines:
        raise RuntimeError("Pico did not identify the 778-step pattern")
    return STEPS.index(lines[-1][0].decode()), int(lines[-1][1])


def main():
    import serial
    from serial.tools.list_ports import comports
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--threshold", type=float, help="temporary probe threshold in volts for both pods")
    args = parser.parse_args()
    ports = [p.device for p in comports() if (p.vid, p.pid) == (0x2e8a, 0x000a)]
    if len(ports) != 1:
        raise SystemExit("Connect exactly one Pico running the LB16 pattern")
    args.output.mkdir(parents=True, exist_ok=False)
    results, mapping = {}, None
    with serial.Serial(ports[0], 115200, timeout=.5) as pico, board.connect() as dev:
        original, _ = status(pico)
        dev.use("standard")
        thresholds = dev.thresholds()
        try:
            if args.threshold is not None:
                dev.set_thresholds(args.threshold, args.threshold)
            for index, ns in enumerate((1000, 200, 80, 40)):
                speed, before = status(pico, str(index + 1).encode())
                if speed != index:
                    raise RuntimeError("Pico did not set requested speed")
                for glitch in (0, 20):
                    label = "%dns-%s" % (ns, "filtered" if glitch else "unfiltered")
                    cap = dev.capture(rate=200e6, seconds=.04, glitch=glitch * 1e-9 or None,
                                      trigger="B7=r", before=.0001, timeout=1)
                    path = str(args.output / (label + ".lb16"))
                    cap.save(path)
                    if cap.trigger is None or cap.samples - cap.trigger != 8000000:
                        raise ValueError("Incomplete triggered capture: " + label)
                    saved = Capture.load(path)  # coalesces adjacent idle runs split by the RLE counter
                    if saved.edges() != cap.edges():
                        raise ValueError("Saved edges differ: " + label)
                    mapping, result = analyze(saved, ns, mapping)
                    _, after = status(pico)
                    if (result["first"] - before) % 65536 > after - before:
                        raise ValueError("Counter does not match Pico serial reports")
                    results[label] = result
                    print(label, result["frames"], "frames,", result["plateau_errors"], "plateau errors,",
                          sum(result["pulses_le_15ns"].values()), "short pulses")
        finally:
            try:
                status(pico, str(original + 1).encode())
            finally:
                dev.set_thresholds(*thresholds)
    # The firmware sends lines 0...7 on GP8...GP15 and lines 8...15 on GP0...GP7 (pattern.c swaps the halves)
    pins = {"GP%d" % ((k + 8) % 16): CHANNELS[mask.bit_length()-1] for k, mask in enumerate(mapping)}
    print(pins)
    (args.output / "report.json").write_text(json.dumps(dict(pins=pins, captures=results), indent=2))
    return int(any(r["plateau_errors"] for r in results.values()))


if __name__ == "__main__":
    sys.exit(main())
