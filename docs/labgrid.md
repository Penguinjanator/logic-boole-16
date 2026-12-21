# The Logic Boole 16 in labgrid tests

[labgrid](https://labgrid.readthedocs.io) is a Python library for automated tests on real hardware: it powers a
board, talks to its console, flashes it, and checks what it does. Its sigrok driver takes logic captures by
running `sigrok-cli`. With the board's sigrok driver, a labgrid test can look at the pins of the device under
test: is the I²C bus alive after boot, does the reset line pulse, how long does the SPI flash stay selected.

## What you need

- Linux, which labgrid is made for
- `sigrok-cli` built with the board's driver, and the two files it loads into the board:
  [PulseView and sigrok-cli](sigrok.md)
- `pip install labgrid`

## The environment file

    targets:
      main:
        resources:
          SigrokDevice:
            driver: logic-boole-16
            channels: "A0,A1"
        drivers:
          SigrokDriver: {}
    tools:
      sigrok-cli: /home/you/sigrok-lb16/bin/sigrok-cli

`tools` names the sigrok-cli that has the board's driver; without it labgrid runs the system's, which does not.
`channels` lists the inputs to record, as sigrok-cli's `--channels` takes them.

## A test

    def test_i2c_bus_is_alive(target, tmp_path):
        la = target.get_driver("SigrokDriver")
        # 100 ms at 1 MS/s; the capture is also saved for PulseView
        rows = la.capture_for_time(str(tmp_path / "boot.sr"), 100, samplerate="1m")
        assert any(row["A1"] == "0" for row in rows), "SCL never went low"

Run it with `pytest --lg-env env.yaml`. Each row is a sample: a dict with `time` and one entry for each channel,
all as text (`{'time': '0', 'A0': '1', 'A1': '0'}`). `capture_samples(file, 5000, samplerate="1m")` takes a number
of samples in place of a time.

Every sample becomes a row, so keep these captures short: 100 ms at 1 MS/s is 100,000 rows. For a long capture or
a protocol, decode the saved file instead:

    import subprocess

    def test_sensor_is_written_to(target, tmp_path):
        la = target.get_driver("SigrokDriver")
        la.capture_for_time(str(tmp_path / "bus.sr"), 1000, samplerate="1m")
        out = subprocess.run(
            ["/home/you/sigrok-lb16/bin/sigrok-cli", "-i", str(tmp_path / "bus.sr"),
             "-P", "i2c:sda=A0:scl=A1", "-A", "i2c=address-write:data-write"],
            capture_output=True, text=True, check=True).stdout
        assert "Address write: 48" in out

## What works

| labgrid call | State |
|---|---|
| `capture_samples()`, `capture_for_time()` | Work |
| `capture()` then `stop()` (a capture in the background) | Fail in labgrid 26.1 with any sigrok device: `AttributeError: 'bytes' object has no attribute 'encode'`. Use the two calls above. The sigrok-cli it started holds the board until the test run ends, so other captures in the same run fail with `OSError` |
| `analyze(["-P", "i2c:sda=A0:scl=A1"], file)` | Works on Linux: runs the decoders on a saved capture and returns their annotations as a list of dicts |

## What labgrid cannot set

labgrid's driver passes the sample rate and the channels to sigrok-cli, and nothing else. So in a labgrid test:

- **The thresholds stay at 1.65 V**, which suits 3.3 V logic and reads 5 V logic too. For 1.8 V logic and below,
  capture with sigrok-cli or with the board's own Python package from the test.
- **There is no trigger.** The capture starts when the call is made.

The board's Python package has both, and is a few lines in a test:

    from logicboole import connect

    def test_reset_pulse(tmp_path):
        with connect() as board:
            cap = board.capture(rate=10e6, seconds=0.2, a=0.9, trigger="A2=f", before=0.01, timeout=5)
        assert cap.ok and cap.trigger is not None
        cap.save(str(tmp_path / "reset.sr"))

## Several boards, or a board on another computer

labgrid's `SigrokUSBDevice` finds a device by its USB IDs and passes its place on the bus to sigrok-cli, which is
how its exporter offers a device over the network:

    resources:
      SigrokUSBDevice:
        match:
          ID_VENDOR_ID: "04b4"
          ID_MODEL_ID: "00f1"
        driver: logic-boole-16
        channels: "A0,A1"

The board changes its ID when its firmware is loaded: it is `04b4:00f3` when plugged in and `04b4:00f1` once
loaded, and sigrok-cli loads it on the first scan. So run `sigrok-cli -d logic-boole-16 --scan` once after
plugging the board in; the match above then finds it.
