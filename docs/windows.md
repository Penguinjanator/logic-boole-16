# The Logic Boole 16 on Windows (beta)

The board works on 64-bit Windows 10 and 11: the app, the command line, the Python package and the MCP server for AI
agents. It takes one step more than on a Mac or Linux: the board needs Microsoft's WinUSB driver, which you install
twice, because the board has two USB IDs. You do that once on each computer.

**Beta** means that we have tested it on one Windows laptop with one board so far. If something does not work, write to
support@nearfieldsupply.com or open an [issue](https://github.com/mgwalkerjr95/logic-boole-16/issues).

You need an administrator's password for the driver, an internet connection, and a USB 3 cable with a USB-C plug for the
board. Computers with an ARM processor (Snapdragon) are not supported.

## 1. Install the software

Install [Python](https://www.python.org/downloads/windows/) 3.9 or later, the 64-bit version, if you do not have it. Then
open PowerShell and run:

    py -m pip install --user pipx
    py -m pipx ensurepath

Close PowerShell, open a new one, and run:

    pipx install logicboole

`logicboole --version` should answer with a version number. If Windows does not know the command, run
`py -m pipx ensurepath` again and open a new PowerShell.

`logicboole --fake` now opens the app with a simulated board, so you can see that this part works. End it with Ctrl-C.

## 2. Install the driver, twice

Download [Zadig](https://zadig.akeo.ie/), a free program that installs Microsoft's WinUSB driver for one USB device at a
time. Unplug any other board with a Cypress or Infineon FX3 chip first: it may use the same USB IDs.

**First, for the board as it comes out of the box:**

1. Plug the board in and start Zadig.
2. Choose Options > List All Devices.
3. Pick **WestBridge** in the list, and check that the USB ID reads **04B4 00F3**.
4. Check that the driver to the right of the green arrow is **WinUSB**, and press Install Driver. It can take a minute.

**Then, for the board with its firmware running:**

1. In PowerShell, run `logicboole check`. It loads the firmware into the board, and then says that Windows cannot open it. That
   is right at this point.
2. In Zadig, choose Device > Refresh List (or start Zadig again), and Options > List All Devices.
3. Pick **Logic Boole 16**, and check that the USB ID reads **04B4 00F1**.
4. Press Install Driver, with WinUSB again.

If Logic Boole 16 is not in the list, run `logicboole check` once more and refresh the list right away: without its driver the
board goes back to being WestBridge after about 30 seconds.

**Choose only these two entries.** Zadig replaces the driver of whatever you pick, and a mouse or keyboard with WinUSB stops
working until you remove that driver in Device Manager.

## 3. Check it

    logicboole check

The last line should start with `The board is ready.` Look at the USB line too: **5 Gbit/s** is right. With 480 Mbit/s the board works,
but carries about a ninth as much: try another USB port, on the other side of the computer if it is a laptop, and then another
cable. On the laptop we tested, one port gave 480 Mbit/s and the other 5 Gbit/s with the same cable.

Then `logicboole` opens the app. Everything else is as in [the software's README](../software/README.md).

## What is different on Windows

- **Fast captures need software 1.5.1 or newer.** On our test laptop, all of 60 test captures that make 190 to 375 MB/s arrived
  whole. With 1.5.0, captures from about 130 MB/s could end early. `pipx upgrade logicboole` brings the newest version. If a
  computer still cannot keep up, the software says so, and what arrived up to there is right.
- **More protocol decoders:** the app decodes I²C, SPI and serial by itself. For sigrok's other decoders, install `sigrok-cli`
  with the 64-bit installer from [sigrok.org](https://sigrok.org/wiki/Downloads). It also needs a Microsoft library that its
  installer does not bring: run `winget install --source winget Microsoft.VCRedist.2010.x64` once. `logicboole` then finds it by itself.
- **PulseView** opens the `.sr` files that `logicboole` saves. Capturing directly from PulseView, sigrok-cli or ngscopeclient needs
  drivers that we have only for macOS and Linux.

## When something does not work

| What you see | What to do |
|---|---|
| "Windows sees the board but cannot open it" | One of the two drivers is missing: do step 2 again, and check both USB IDs. If both are there, close other programs that use the board |
| Code 28 in Device Manager | The same: that entry has no driver yet |
| "The board: not on USB." | Try another cable and another port. A cable made only for charging carries no data |
| `pipx` or `logicboole` is not recognized | Close PowerShell and open a new one. If that does not help, run `py -m pipx ensurepath` again |
| "libusb-package has no DLL for this Python" | Python is the 32-bit or the ARM version. Install the 64-bit version (x86-64) and install the software again with it |

More in [Troubleshooting](troubleshooting.md).
