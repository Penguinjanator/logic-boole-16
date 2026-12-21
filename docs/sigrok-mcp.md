# The Logic Boole 16 with a sigrok MCP server

**The board has its own MCP server**, `logicboole mcp`, which is the direct way for an AI agent to use it: it
has the board's triggers, thresholds, measurements and decoders, and needs only `pipx install logicboole`. The
[software's README](../software/README.md#with-an-ai-agent) sets it up.

This page is for the other case: your agent already works through
[sigrok-mcp-server](https://github.com/KenosInc/sigrok-mcp-server), for other instruments, and you want the board
in the same place. That server runs `sigrok-cli` for every request, so it sees whatever your sigrok-cli sees.

## Setting it up

1. Build `sigrok-cli` with the board's driver and put the two files it loads into the board in
   `~/.local/share/sigrok-firmware`: [PulseView and sigrok-cli](sigrok.md).

2. Build the server from its source. It needs [Go](https://go.dev) 1.25 or newer.

        git clone https://github.com/KenosInc/sigrok-mcp-server
        cd sigrok-mcp-server
        go build -o sigrok-mcp-server ./cmd/sigrok-mcp-server

   The project's Docker image will not do: it brings its own sigrok-cli, which does not have the board's driver.

3. Tell your agent about it, with `SIGROK_CLI_PATH` naming the sigrok-cli from step 1.

   Claude Code:

        claude mcp add sigrok -e SIGROK_CLI_PATH=$HOME/sigrok-lb16/bin/sigrok-cli \
            -e SIGROK_TIMEOUT_SECONDS=120 -- /path/to/sigrok-mcp-server

   Claude Desktop, Cursor and others that take a JSON file:

        {
          "mcpServers": {
            "sigrok": {
              "command": "/path/to/sigrok-mcp-server",
              "env": {
                "SIGROK_CLI_PATH": "/home/you/sigrok-lb16/bin/sigrok-cli",
                "SIGROK_TIMEOUT_SECONDS": "120"
              }
            }
          }
        }

The server stops a sigrok-cli run after 30 seconds unless `SIGROK_TIMEOUT_SECONDS` says otherwise. A capture that
waits for a trigger needs the longer time.

## Using it

Ask the agent in plain words ("capture a second of I²C on A0 and A1 and tell me what the sensor answers"). What
it then sends to the server's tools:

| Tool | For the board |
|---|---|
| `list_supported_hardware` | Lists `logic-boole-16` when step 3 is right |
| `scan_devices` | Finds the board, and loads its firmware on the way |
| `check_firmware_status` | Says whether the two files are in `~/.local/share/sigrok-firmware` |
| `capture_data` | `driver`: `logic-boole-16`. `config`: `samplerate=10m`, or with a threshold `samplerate=10m:voltage_threshold=0.9-0.9`. `channels`: `A0,A1`. `time` (milliseconds) or `samples`. `triggers`: `A0=f`. `output_file`: where the capture goes, for the two tools below |
| `decode_protocol` | `input_file`: the capture. `protocol_decoders`: `i2c:sda=A0:scl=A1`, `spi:clk=A0:mosi=A1:miso=A2:cs=A3`, `uart:rx=A0:baudrate=115200` |
| `render_waveform` | Draws a capture as text |

The channels are `A0` ... `A7` and `B0` ... `B7`. The threshold is half the logic voltage, and one value serves
both pods here. [PulseView and sigrok-cli](sigrok.md) lists the settings and what the sigrok driver leaves out.

One program uses the board at a time: close the board's app and its own MCP server before capturing through this
one.
