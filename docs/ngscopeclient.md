# The Logic Boole 16 with ngscopeclient

[ngscopeclient](https://www.ngscopeclient.org) is an open-source waveform viewer and protocol analyzer that draws
on the GPU, so captures of tens of millions of samples pan and zoom smoothly and can be viewed alongside
oscilloscopes and power supplies in one window. The board works with it in two ways.

<img src="images/ngscopeclient.png" alt="ngscopeclient drawing all 16 channels of a Logic Boole 16 live at 100 MS/s">

| Way | What you do | What you need |
|---|---|---|
| **Through files** | Capture a `.vcd` file with the board's own software, import it into any ngscopeclient | `pipx install logicboole` and any release of ngscopeclient |
| **Live, with the driver** | Capture directly from ngscopeclient through the board's TCP bridge | `logicboole bridge` (installed from this repository) and ngscopeclient built with our driver (below) |

## Through files

    logicboole capture bus.vcd -r 10e6 -t 0.1       # 100 ms at 10 MS/s

In ngscopeclient, choose **Add > Import > VCD** and pick `bus.vcd`. This works with the ready-made ngscopeclient
downloads from [ngscopeclient.org](https://www.ngscopeclient.org) and gives you everything the board's own software
has (multi-stage triggers, the glitch filter, the 750 MS/s design).

## Live, with the driver

ngscopeclient reaches USB logic analyzers through a small helper program called a **bridge**, which talks to the
board over USB and offers it on two local TCP ports (`5025` and `5026`). So live capture has two parts:

1. **`logicboole bridge`**, part of the board's Python package, which loads the board's firmware and FPGA design
   by itself. Until the next PyPI release is out, install the current GitHub copy of `logicboole` (or run
   `./logicboole bridge` directly from a clone of this repository):

       pipx install --force "git+https://github.com/mgwalkerjr95/logic-boole-16#subdirectory=software"

2. **The `logicboole` driver** inside ngscopeclient's library (`libscopehal`), which you build once from our
   branch.

### Building ngscopeclient with the driver

**macOS** (with [Homebrew](https://brew.sh)):

    brew install git pkg-config libsigc++ glfw cmake ninja yaml-cpp catch2 libomp hidapi libpng \
        vulkan-headers vulkan-loader glslang shaderc spirv-tools molten-vk

**Debian 12+, Ubuntu 24.04+, Raspberry Pi OS:**

    sudo apt install build-essential git cmake ninja-build pkgconf libgtk-3-dev libsigc++-3.0-dev \
        libyaml-cpp-dev catch2 libglfw3-dev curl xz-utils libhidapi-dev libpng-dev lsb-release \
        dpkg-dev file libvulkan-dev glslang-dev glslang-tools spirv-tools glslc

(If your release does not have `libsigc++-3.0-dev`, install `libsigc++-2.0-dev` instead.)

On Linux, install the board's USB permission rule once if you have not already:

    logicboole check            # prints the one-line sudo command if the rule is missing

Then clone ngscopeclient, switch its `lib` folder (`libscopehal`) to our `logic-boole-16` branch, and build:

    git clone --recursive https://github.com/ngscopeclient/scopehal-apps
    git -C scopehal-apps/lib fetch https://github.com/mgwalkerjr95/scopehal logic-boole-16
    git -C scopehal-apps/lib checkout FETCH_HEAD

    mkdir scopehal-build && cd scopehal-build
    # Linux:
    cmake ../scopehal-apps -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_DOCS=OFF -DBUILD_TESTING=OFF
    # macOS (instead of the cmake line above):
    cmake ../scopehal-apps -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_PREFIX_PATH="$(brew --prefix);$(brew --prefix)/opt/libomp" -DBUILD_DOCS=OFF -DBUILD_TESTING=OFF

    ninja

`src/ngscopeclient/ngscopeclient` inside `scopehal-build` is the program. Building takes a few minutes on an Apple
Silicon Mac or desktop PC, and about half an hour on a Raspberry Pi 5.

### Connecting

Start the bridge in a terminal on the computer the board is plugged into:

    logicboole bridge

(With no board plugged in, `logicboole bridge --fake` runs a stand-in board so you can try the setup first.)

In another terminal, start ngscopeclient pointed at the bridge:

    ./src/ngscopeclient/ngscopeclient lb16:logicboole:twinlan:localhost:5025

Or start ngscopeclient plain, choose **Add > Oscilloscope > Connect...**, and enter:

- **Nickname:** `lb16`
- **Driver:** `logicboole`
- **Transport:** `twinlan`
- **Path:** `localhost:5025`

To capture from a board plugged into another computer (such as a Raspberry Pi on the bench), run `logicboole bridge`
there and forward its two ports over SSH:

    ssh -L 5025:127.0.0.1:5025 -L 5026:127.0.0.1:5026 pi@raspberrypi.local logicboole bridge

Then connect ngscopeclient on your computer to `localhost:5025` as above.

### Settings in ngscopeclient

| Setting | Where it is |
|---|---|
| Channels | `A0` ... `A7` (**Digital Bank 1**) and `B0` ... `B7` (**Digital Bank 2**) in the **Stream Browser** on the left; drag any channel into the waveform view |
| Sample rate | **Timebase > Sample Rate** in the Stream Browser: `200 MS/s` down to `1 kS/s` |
| Capture length | **Timebase > Memory Depth** in the Stream Browser: `1 kS` up to `1 GS` (1 billion samples) |
| Threshold | Right-click or open a channel in **Digital Bank 1** (pod A) or **Digital Bank 2** (pod B). Each pod of eight inputs shares one threshold: `0.3 V` to `3.0 V` on V1.0.0 boards, `0.3 V` to `6.0 V` on V1.0.1. Starts at `1.65 V` (3.3 V logic) |
| Trigger | **Setup > Trigger...** (found in hardware by the board's FPGA): **Edge** (`Rising`, `Falling`, `Any`) or **Pulse Width** (`Less than`, `Greater than`, `Between`; `Rising` selects a high pulse, `Falling` a low pulse), plus the pre-trigger offset. *(The "Lower Level" voltage box shown for digital triggers in ngscopeclient's dialog is unused; the pod threshold sets the logic level.)* |
| Starting a capture | The green **Start** button (continuous triggered captures), **Single** (`1▶`, one triggered capture), **Force** (`1⚡`, one capture right away without waiting for the trigger), and **Stop** |

While waiting for a trigger, the board keeps its newest 8,184 input changes in its FPGA FIFO; if busy signals or an
early trigger leave fewer pre-trigger samples than the offset asked for, the waveform starts where the kept samples
begin so the trigger stays aligned at the trigger marker.

## What the driver leaves out

The board's own software (`logicboole capture` and `logicboole` in the browser) does these and the ngscopeclient
driver does not yet: the 750 MS/s 4-channel / 375 MS/s 8-channel fast design, the glitch filter, external capture
clocking, reading the Raspberry Pi header lines, the `TRIG IN` pin, and multi-stage triggers. Capture a `.vcd` file
with `logicboole capture` and import it into ngscopeclient when you need one of them.

One program uses the board at a time: close the board's browser app, PulseView, or an agent's MCP server before
capturing through the bridge.

## When something does not work

| What you see | What to do |
|---|---|
| `logicboole: error: invalid choice: 'bridge'` | Your installed copy is PyPI's `1.3.1`; update from GitHub with `pipx install --force "git+https://github.com/mgwalkerjr95/logic-boole-16#subdirectory=software"` (or run `./logicboole bridge` from a clone of this repository) |
| `logicboole bridge` says no Logic Boole 16 is on USB | Check the USB-C cable and port (charge-only cables carry no data). On macOS, click **Allow** if asked *"Allow accessory to connect?"*. On Linux, run `logicboole check` to check the udev rule |
| `cmake` stops at *"Unrecognized version tag"* | Clone with full tags (`git fetch --tags` inside `scopehal-apps`), not `--depth 1` |
| Connection fails or warns *"Bad IDN response"* | Make sure `logicboole bridge` is running first, the transport is **`twinlan`** (not `lan`), and the path is `localhost:5025` (the bridge uses both `5025` and `5026`) |
| Pressing Start returns to `STOPPED` right away | Look at the terminal running `logicboole bridge` (or ngscopeclient's log): another program (`PulseView`, `sigrok-cli`, `logicboole`) is holding the board, or the board was unplugged |
