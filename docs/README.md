# Documents

The board's documents moved to a folder for each board version. The quick start guide and the datasheet,
once `docs/quick-start.pdf` and `docs/datasheet.pdf`, are in [boards/v1.0.1/docs/](../boards/v1.0.1/docs/) (and
[boards/v1.0.0/docs/](../boards/v1.0.0/docs/) for V1.0.0), and what was in `hardware/` is in each version's
`hardware/` folder.

Here:

- [Windows](windows.md) — setting up the software and the driver on Windows 10 and 11 (beta)
- [PulseView and sigrok-cli](sigrok.md) — capturing directly into PulseView and `sigrok-cli` with the
  `logic-boole-16` driver, or opening saved `.sr` files
- [ngscopeclient](ngscopeclient.md) — live 16-channel GPU waveform capture through `logicboole bridge`, or
  importing `.vcd` files
- [labgrid](labgrid.md) — automated hardware tests with labgrid's `SigrokDriver` or the `logicboole` Python
  package
- [sigrok MCP server](sigrok-mcp.md) — adding the board to an existing `sigrok-mcp-server` setup
- [Protocol](protocol.md) — the USB requests, the FPGA's registers and the sample stream
- [Troubleshooting](troubleshooting.md) — what to check when something does not work
- `images/` — the pictures on the repository's front page and guides
