# Copyright (C) 2026 Michael Walker
# SPDX-License-Identifier: GPL-3.0-or-later

"""A bridge between ngscopeclient (libscopehal) and the Logic Boole 16.

ngscopeclient does not talk to USB devices such as this board itself: for those it has "bridges", small programs
that hold the device and offer it on two TCP ports.  This is the board's.  It uses the board's own Python library,
so a capture is made as "logicboole capture" makes it, and passes the result on to libscopehal's "logicboole"
driver (LogicBooleOscilloscope.cpp).

    logicboole bridge                   the board, on 127.0.0.1 ports 5025 and 5026
    logicboole bridge --fake            a stand-in for the board: nothing needs to be plugged in

In ngscopeclient: Add > Oscilloscope > Connect..., driver "logicboole", transport "twinlan", path "localhost:5025".

The control port (5025) takes one command a line, as text, and answers the ones that end in "?" with one line:

    *IDN?                   Near Field Supply,Logic Boole 16,<serial>,<firmware>.<FPGA design>
    REV?                    the board's revision: V1.0.0, V1.0.1
    RATES?  DEPTHS?         the sample rates (Hz) and capture lengths (samples) to offer, with commas between
    RATE <Hz>  RATE?        the sample rate; the board takes the nearest of 200 MS/s / 1, / 2, / 3 ...
    DEPTH <samples>  DEPTH? the capture's length
    A:THRESH <V>  A:THRESH? pod A's threshold in volts at the probe (B: likewise).  It is held to what the board
                            takes, and the answer is what is set: the nearest step
    THRESH:RANGE?           the lowest and highest threshold the board takes, in volts
    TRIG:SOU <A0 ... B7>    an edge trigger: the input ...
    TRIG:EDGE:DIR <RISING|FALLING|ANY>          ... and the edge
    TRIG:TEXT <text>        a trigger in the board's own words in place of that: "A3=1 pulse 1us..5us",
                            "B7=f then B0=r", "A0=0 for 2ms" (trigger.py lists them)
    TRIG:TEXT?              the trigger as it stands, in those words
                            (a trigger that the board cannot make is kept all the same, ERR? says what is wrong with
                            it, and a capture that would wait for it fails: none is made with the trigger before it)
    TRIG:DELAY <fs>         how much of the capture lies before the trigger, in femtoseconds
    START <n>               captures one after another, each waiting for the trigger
    SINGLE <n>              one capture, which waits for the trigger
    FORCE <n>               one capture now, without waiting for the trigger
    STOP                    ends that
    ARMED?                  1 while a capture is wanted or runs, else 0
    ERR?                    what went wrong last, as text (an empty line: nothing); asking clears it, and so does
                            the next START, SINGLE or FORCE

<n> is a number the client chooses; each capture says which of them it answers, so that the client can tell a
capture it no longer wants (it stopped, or asked again with other settings) from the one it waits for.  A setting
that changes while a capture waits or runs starts that capture again.  Commands that are not known are ignored.
One client is served at a time: a second one is let go after two seconds.

The data port (the control port + 1) sends each capture as a block, low byte first:

    uint32  "LB16" (0x3631424C)
    uint32  the capture's number, counted from 1
    uint32  the <n> of the command that asked for it
    uint32  flags: bit 0 the capture overflowed (it is whole up to its last sample), bit 1 it ended early
            because it had grown too large, bit 2 the board's software found a problem with it (ERR? says what)
    int64   femtoseconds a sample
    int64   the number of the trigger sample, or -1 if the capture did not wait for a trigger
    int64   how many samples before the trigger were asked for (the board keeps its last 8184 changes of the
            inputs while it waits, so busy signals leave fewer than that: the trigger sample's number says)
    uint64  how many samples the capture holds
    uint64  how many runs follow
    uint16  [runs] the 16 inputs during each run: bit 0 is A0 ... bit 15 is B7
    uint64  [runs] how many samples each run lasted

The client answers each block it has read with its uint32 capture number.  With START, the next capture begins
when that answer has arrived, so a slow client is not sent captures faster than it reads them.
"""

import argparse
import errno
import os
import select
import socket
import struct
import sys
import threading
import time

from . import board as B
from . import trigger as T
from .capture import CHANNELS

MAGIC = 0x3631424C
HEADER = struct.Struct("<IIIIqqqQQ")
OVERFLOW, EARLY, PROBLEM = 1, 2, 4
FS = 10 ** 15                               # femtoseconds a second
RATES = [200e6, 100e6, 50e6, 25e6, 20e6, 10e6, 5e6, 2e6, 1e6, 500e3, 200e3, 100e3, 50e3, 20e3, 10e3, 5e3, 2e3, 1e3]
DEPTHS = [m * 10 ** e for e in range(3, 9) for m in (1, 2, 5)] + [10 ** 9]
EDGES = {"RISING": "r", "FALLING": "f", "ANY": "e"}
BUSY_WAIT = 2.0                             # seconds a second client waits for the first to leave


def say(line):
    print(line, file=sys.stderr, flush=True)


def words(e):
    """What an exception says; its name if it says nothing (a MemoryError): ERR? is never empty after a failure."""
    return str(e) or type(e).__name__


class Bridge:
    """The board, and what stays the same from one client to the next."""

    def __init__(self, backend, verbose=False, dump=None):
        self.backend, self.verbose, self.dump = backend, verbose, dump
        self.dumped = 0
        self.board = None
        self.connect()

    def connect(self):
        if self.board is None:
            board = B.connect(backend=self.backend, log=say)
            try:
                s, r = board.status(), board.registers()
                self.serial = board.dev.serial() or "NO_SERIAL"
                self.version = "%d.%d" % (s["version"], r["version"])
                self.fastest = r["fastest"]
            except Exception:
                board.close()
                raise
            self.board = board
        return self.board

    def lost(self):
        """After a request has failed: the board is opened again when the next capture is asked for."""
        if self.board is not None:
            try:
                self.board.close()
            except Exception:
                pass
            self.board = None

    def idn(self):
        return "Near Field Supply,Logic Boole 16,%s,%s" % (self.serial.replace(",", " "), self.version)


class Session:
    """One client: its two connections, its settings, and the thread that makes its captures."""

    def __init__(self, bridge, control, data):
        self.bridge, self.control, self.data = bridge, control, data
        self.cond = threading.Condition()
        revision = bridge.board.revision
        a, b = bridge.board.thresholds()
        self.rate, self.depth, self.delay = 1e6, 100000, 0
        self.source, self.direction, self.text = "A0", "RISING", None
        self.a, self.b = a, b
        self.low, self.high = revision.low, revision.high
        self.revision = revision
        self.set_a = self.set_b = None      # a threshold the client has asked for, which the next capture sets
        self.armed, self.mode, self.arm = False, "single", 0
        self.restart = self.closing = False
        self.sequence, self.unacked = 0, None
        self.error = ""

    # ---- the control port ----

    def serve(self):
        worker = threading.Thread(target=self._work, daemon=True)
        acks = threading.Thread(target=self._acks, daemon=True)
        worker.start()
        acks.start()
        try:
            with self.control.makefile("r", encoding="ascii", errors="replace", newline="\n") as lines:
                for line in lines:
                    reply = self._command(line)
                    if reply is not None:
                        self.control.sendall(reply.encode("ascii", "replace") + b"\n")
        except OSError:
            pass
        finally:
            with self.cond:
                self.closing = True
                self.cond.notify_all()
            for sock in (self.control, self.data):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                sock.close()
            worker.join()
            acks.join()

    def trigger_text(self):
        return self.text if self.text is not None else "%s=%s" % (self.source, EDGES[self.direction])

    def _command(self, line):
        text = line.strip().lstrip(":")
        if not text:
            return None
        name, _, arg = text.partition(" ")
        name, arg = name.upper(), arg.strip()
        if self.bridge.verbose:
            say("< %s" % text)
        with self.cond:
            try:
                reply = self._do(name, arg)
            except (ValueError, OverflowError, B.BoardError) as e:      # (a TriggerError is a ValueError)
                self.error = words(e)
                say("%s: %s" % (text, e))
                reply = "" if name.endswith("?") else None
            self.cond.notify_all()
        if reply is not None and self.bridge.verbose:
            say("> %s" % reply)
        return reply

    def _step(self, v):
        """The threshold the board can make that is nearest to v volts, within what the board takes."""
        r = self.revision
        duty = r.duty_for(min(max(v, self.low), self.high))
        if r.volts(duty) > self.high:       # (the nearest step may lie just past the end of the range)
            duty -= 1
        elif r.volts(duty) < self.low:
            duty += 1
        return r.volts(duty)

    def _changed(self):
        if self.armed:
            self.restart = True

    def _do(self, name, arg):
        if name == "*IDN?":
            return self.bridge.idn()
        if name == "REV?":
            return self.revision.name
        if name == "RATES?":
            return ",".join("%d" % r for r in RATES if r <= self.bridge.fastest)
        if name == "DEPTHS?":
            return ",".join("%d" % d for d in DEPTHS)
        if name == "RATE?":
            return "%.10g" % self.rate
        if name == "DEPTH?":
            return "%d" % self.depth
        if name == "THRESH:RANGE?":
            return "%g,%g" % (self.low, self.high)
        if name in ("A:THRESH?", "B:THRESH?"):
            return "%.4f" % (self.a if name[0] == "A" else self.b)
        if name == "TRIG:TEXT?":
            return self.trigger_text()
        if name == "ARMED?":
            return "1" if self.armed else "0"
        if name == "ERR?":
            error, self.error = self.error, ""
            return " ".join(error.split())
        if name.endswith("?"):
            return ""                       # not known: an empty answer, so that the client does not wait for one

        if name == "RATE":
            self.rate = B.nearest_rate(float(arg), self.bridge.fastest)[1]
            self._changed()
        elif name == "DEPTH":
            depth = int(float(arg))
            if not 1 <= depth < 1 << 40:
                raise ValueError("A capture has 1 to 2^40 samples.")
            self.depth = depth
            self._changed()
        elif name in ("A:THRESH", "B:THRESH"):
            v = self._step(float(arg))
            if name[0] == "A":
                self.a = self.set_a = v
            else:
                self.b = self.set_b = v
            self._changed()
        elif name == "TRIG:DELAY":
            self.delay = max(0, int(float(arg)))
            self._changed()
        elif name == "TRIG:SOU":
            if arg.upper() not in CHANNELS:
                raise ValueError("%s is not an input: they are A0 ... A7 and B0 ... B7." % arg)
            self.source, self.text = arg.upper(), None
            self._changed()
        elif name == "TRIG:EDGE:DIR":
            if arg.upper() not in EDGES:
                raise ValueError("An edge is RISING, FALLING or ANY.")
            self.direction, self.text = arg.upper(), None
            self._changed()
        elif name == "TRIG:TEXT":
            self.text = arg                 # kept even if the board cannot make it: the capture then fails and says
            self._changed()                 # why, where the trigger before it would be the wrong one without a word
            T.parse(arg, self.rate)         # (raises if it is not a trigger)
        elif name in ("START", "SINGLE", "FORCE"):
            self.arm = (int(arg) if arg else self.arm + 1) & 0xFFFFFFFF
            self.error = ""                 # what went wrong before is not this capture's
            self.mode = {"START": "run", "SINGLE": "single", "FORCE": "force"}[name]
            self.armed, self.restart, self.unacked = True, True, None
        elif name == "STOP":
            self.armed = False
        return None

    # ---- the data port ----

    def _acks(self):
        """The client's answers: the number of each block it has read."""
        try:
            while True:
                raw = b""
                while len(raw) < 4:
                    more = self.data.recv(4 - len(raw))
                    if not more:
                        raise OSError("closed")
                    raw += more
                with self.cond:
                    if self.unacked is not None and struct.unpack("<I", raw)[0] >= self.unacked:
                        self.unacked = None
                        self.cond.notify_all()
        except OSError:
            with self.cond:
                self.closing = True
                self.cond.notify_all()
            try:
                self.control.shutdown(socket.SHUT_RDWR)     # (ends serve()'s loop)
            except OSError:
                pass

    def _work(self):
        try:
            self._captures()
        except Exception as e:              # not one that is expected: the client is let go, not left waiting
            say("The bridge could not go on with this client: %s: %s" % (type(e).__name__, e))
            with self.cond:
                self.closing = True
                self.cond.notify_all()
            try:
                self.control.shutdown(socket.SHUT_RDWR)         # (ends serve()'s loop)
            except OSError:
                pass

    def _captures(self):
        while True:
            with self.cond:
                while not self.closing and not (self.armed and self.unacked is None):
                    self.cond.wait()
                if self.closing:
                    return
                arm, mode = self.arm, self.mode
                self.restart = False
                rate, depth = self.rate, self.depth
                text = None if mode == "force" else self.trigger_text()
                before = min(self.delay * rate // FS, depth - 1) if text else 0
                before = int(before)
                a, b = self.set_a, self.set_b
            unwanted = lambda: self.closing or self.restart or not self.armed or self.arm != arm  # noqa: E731
            cap = None
            for attempt in (1, 2):
                try:
                    board = self.bridge.connect()
                    cap = board.capture(rate=rate, samples=depth - before, trigger=text, samples_before=before,
                                        a=a, b=b, cancel=unwanted)
                    break
                except (B.BoardError, ValueError, OSError, MemoryError) as e:
                    gone = isinstance(e, (B.Gone, OSError))
                    if gone:                            # the board has left USB: it is opened again
                        self.bridge.lost()
                    if gone and attempt == 1 and not unwanted():
                        # unplugged and plugged in again, or sent back to its boot loader by another program:
                        # it is looked for once more, loaded, and the capture asked for again
                        say("The board left USB (%s): looking for it again." % e)
                        time.sleep(1.0)
                        continue
                    say("The capture failed: %s" % words(e))
                    with self.cond:
                        if not unwanted():              # (else another has been asked for, and this is not its error)
                            self.error = words(e)
                            self.armed = False
                    break
            if cap is None:
                continue
            with self.cond:
                if unwanted() or cap.stopped == "stopped":
                    continue
                if mode != "run":
                    self.armed = False
                self.sequence += 1
                sequence = self.unacked = self.sequence
                if cap.problems:
                    self.error = "; ".join(cap.problems)
            flags = (OVERFLOW if cap.overflow else 0) | (EARLY if cap.stopped else 0) | (PROBLEM if cap.problems else 0)
            values, lengths = cap.values, cap.lengths
            if sys.byteorder != "little":
                values, lengths = values[:], lengths[:]
                values.byteswap()
                lengths.byteswap()
            at = -1 if cap.trigger is None else cap.trigger
            head = HEADER.pack(MAGIC, sequence, arm, flags, round(FS / cap.rate), at, before, cap.samples, len(values))
            say("capture %d: %d samples at %.10g S/s, %d runs%s%s%s"
                % (sequence, cap.samples, cap.rate, len(values),
                   "" if at < 0 else ", trigger at sample %d" % at,
                   ", overflowed" if cap.overflow else "",
                   "; problems: " + "; ".join(cap.problems) if cap.problems else ""))
            if self.bridge.dump:            # every block as it is sent, for looking at afterwards
                self.bridge.dumped += 1
                name = os.path.join(self.bridge.dump, "capture-%05d.bin" % self.bridge.dumped)
                with open(name, "wb") as f:
                    f.write(head)
                    f.write(memoryview(values))
                    f.write(memoryview(lengths))
            try:
                self.data.sendall(head)
                self.data.sendall(memoryview(values))
                self.data.sendall(memoryview(lengths))
            except OSError:
                with self.cond:
                    self.closing = True
                return


def turn_away(listeners, over):
    """While a client is served: another one that connects is let go once it has waited BUSY_WAIT seconds, so that
    it does not hang.  Until then it stays in the queue, because the client that is served may be about to leave
    (ngscopeclient that connects again), and then the next one is served as usual."""
    since = None
    while not over.wait(0.1):
        try:
            if not select.select([listeners[0]], [], [], 0)[0]:
                since = None
                continue
            since = since or time.monotonic()
            if time.monotonic() - since < BUSY_WAIT:
                continue
            since = None
            control, peer = listeners[0].accept()
            control.close()
            listeners[1].settimeout(1)
            listeners[1].accept()[0].close()
        except OSError:                     # (it has left by itself, or did not come to the data port)
            continue
        say("%s was let go: this bridge serves one ngscopeclient at a time, and one is connected." % peer[0])


def listen(host, port):
    """The two sockets, bound but not listening yet; None if they cannot be had, which it says."""
    listeners = []
    for p in (port, port + 1):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # On Windows SO_REUSEADDR can bind over an active listener.
        option = socket.SO_EXCLUSIVEADDRUSE if sys.platform == "win32" else socket.SO_REUSEADDR
        s.setsockopt(socket.SOL_SOCKET, option, 1)
        listeners.append(s)
        try:
            s.bind((host, p))
        except OSError as e:
            for s in listeners:
                s.close()
            if e.errno == errno.EADDRINUSE or getattr(e, "winerror", None) == 10048:
                say("Port %d is in use: another bridge may be running.  End that one, or give this one another port: "
                    "--port %d." % (p, port + 10 if port < 65000 else 5035))
            else:
                say("%s, port %d: %s" % (host, p, e.strerror or e))
            return None
    return listeners


def serve(backend, host="127.0.0.1", port=5025, verbose=False, dump=None, stop=None, ready=None):
    if not 1 <= port <= 65534:              # (the data port is the next one)
        say("The port is a number from 1 to 65534.")
        return 1
    if dump:
        os.makedirs(dump, exist_ok=True)
    listeners = listen(host, port)
    if listeners is None:
        return 1
    bridge = None
    try:
        try:
            bridge = Bridge(backend, verbose, dump)
        except B.BoardError as e:
            say(str(e))
            return 1
        for s in listeners:
            s.listen(1)
        if stop is not None:
            listeners[0].settimeout(0.1)
        if ready is not None:
            ready.set()
        say("Logic Boole 16 %s, serial %s: waiting for ngscopeclient on %s, ports %d and %d.  In ngscopeclient: "
            "driver \"logicboole\", transport \"twinlan\", path \"%s:%d\".  Ctrl-C ends this."
            % (bridge.board.revision.name, bridge.serial, host, port, port + 1,
               "localhost" if host in ("127.0.0.1", "0.0.0.0") else host, port))
        while stop is None or not stop.is_set():
            try:
                control, peer = listeners[0].accept()
            except socket.timeout:
                continue
            control.settimeout(None)
            listeners[1].settimeout(10)
            try:
                data, _ = listeners[1].accept()
            except socket.timeout:
                say("%s connected to port %d but not to port %d: it is let go." % (peer[0], port, port + 1))
                control.close()
                continue
            data.settimeout(None)
            for sock in (control, data):
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            say("%s connected." % peer[0])
            # The board may have left USB and come back since the last client (unplugged, or loaded again by
            # another program): then the first try finds the old handle dead, and the second opens the board again.
            session = None
            for attempt in (1, 2):
                try:
                    bridge.connect()
                    session = Session(bridge, control, data)
                    break
                except (B.BoardError, OSError) as e:
                    bridge.lost()
                    if attempt == 2:
                        say(str(e))
                        control.close()
                        data.close()
            if session is not None:
                over = threading.Event()
                others = threading.Thread(target=turn_away, args=(listeners, over), daemon=True)
                others.start()
                try:
                    session.serve()
                finally:
                    over.set()
                    others.join()
            say("%s disconnected." % peer[0])
    except KeyboardInterrupt:
        return 0
    finally:
        for s in listeners:
            s.close()
        if bridge is not None:
            bridge.lost()
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="A bridge between ngscopeclient (libscopehal) and the Logic Boole 16.")
    p.add_argument("--host", default="127.0.0.1", help="the address to listen on (default 127.0.0.1: this computer "
                                                         "only; 0.0.0.0 lets other computers use the board)")
    p.add_argument("--port", type=int, default=5025, help="the control port; the data port is the next one (default 5025)")
    p.add_argument("--fake", action="store_true", help="use a stand-in for the board (nothing needs to be plugged in)")
    p.add_argument("--verbose", action="store_true", help="print every command and answer")
    p.add_argument("--dump", metavar="FOLDER", help="also write every capture sent to a file in this folder, as it "
                                                    "goes to the data port")
    args = p.parse_args(argv)
    if args.fake:
        from . import fake
        backend = fake.FakeBus()
    else:
        from . import usb as backend
    return serve(backend, args.host, args.port, args.verbose, args.dump)


if __name__ == "__main__":
    sys.exit(main())
