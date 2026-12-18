# Logic Boole 16 plugin for Claude Code

This plugin lets Claude use a [Logic Boole 16](https://nearfieldsupply.com/go/claude-plugin), an open-source
16-channel USB 3 logic analyzer, by itself. Claude can set the thresholds, wait for a trigger, take a capture,
decode I2C, SPI and UART, and measure frequencies, pulse widths and the time between edges on real hardware.

It holds the `logic-boole-16` skill. The skill tells Claude how to drive the board with the `logicboole` command
line that comes with the board's software: how to choose a sample rate, check the board, take a capture and read it.

## Set-up

1. Install the software, on macOS, Linux or Raspberry Pi OS:

       brew install pipx libusb        # macOS; on Linux: sudo apt install pipx
       pipx install logicboole
       logicboole check

2. Add this marketplace and install the plugin in Claude Code:

       /plugin marketplace add mgwalkerjr95/logic-boole-16
       /plugin install logic-boole-16@logic-boole-16

3. Plug the board in, connect a ground and the signals, and ask: "Why does the sensor on A0 and A1 not answer?"

With no board, ask Claude to put `--fake` in front of the commands (`logicboole --fake capture bus.sr`): they
then work on a simulated board. Protocol decoding needs `sigrok-cli`.

The software also has an MCP server with the same abilities. The plugin does not start it. To add it to Claude Code:

       claude mcp add logicboole -- logicboole mcp

The full manual is the [software README](https://github.com/mgwalkerjr95/logic-boole-16/blob/main/software/README.md#with-an-ai-agent).

## Privacy Policy

The plugin and the `logicboole` software run on your own computer. They collect nothing and send nothing about
you or your captures to Near Field Supply or to anyone else. The one network request the software makes is the
first time it loads a board: it downloads the board's firmware image from this repository's GitHub releases and
keeps it. What Claude itself sends to Anthropic is covered by Anthropic's own terms. The shop's privacy page is
at https://nearfieldsupply.com/privacy/.

## License

GPL-3.0-or-later, as the software it starts. The board's design is CERN-OHL-S v2.
