# Copyright (C) 2026 Michael Walker
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Claude plugin's copy of the skill: the software's skill, less what a directory plugin may not say.

The Claude directory refuses a plugin whose text tells Claude to install or upgrade a program, or to add an
MCP server the plugin does not declare. plugin_text() takes those passages out of the software's SKILL.md;
`python3 software/tests/plugin_skill.py` writes the result to claude-plugin/skills/. A test compares the two.
"""
import os

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(HERE, "skills", "logic-boole-16", "SKILL.md")
COPY = os.path.join(HERE, "..", "claude-plugin", "skills", "logic-boole-16", "SKILL.md")

CHANGES = [
    ("""This file goes with the software it came with (`logicboole --version`). If a command or option written here is
refused as unknown, the software is older than this file: `pipx upgrade logicboole`. If the software has a
command this file does not describe, this file is the older one: `logicboole skill --install` puts the one that
matches in place (from a copy of the repository, `cp -r software/skills/logic-boole-16 ~/.claude/skills/` does
the same). After an upgrade, the next command loads the new firmware and FPGA design into a board that stayed
plugged in, and says so in a line.
""",
     """This file goes with the `logicboole` software (`logicboole --version`). If a command or option written here is
refused as unknown, the software is older than this file: say so, and leave the upgrade to the user. After an
upgrade, the next command loads the new firmware and FPGA design into a board that stayed plugged in, and says
so in a line.
"""),
    ("""Use `logicboole` if it is on the PATH (`pipx install logicboole` puts it there). Otherwise the repository's top
folder has a launcher that needs nothing installed: `./logicboole` from there (it needs Python 3.9 or later, and libusb).
""",
     """Use `logicboole`, which the user installs as the plugin's README says. If it is not on the PATH, say so and
stop: installing it is the user's step.
"""),
    ("""means the app, an MCP server or
another command has it""",
     """means the app or
another command has it"""),
    ("""It needs the `sigrok-cli` program; if it is missing the command says how to install it
(`brew install sigrok-cli`, `sudo apt install sigrok-cli`), which is the user's decision.
""",
     """It needs the `sigrok-cli` program; if it is missing the command says so, and installing it is the user's
decision.
"""),
]
CUT_FROM, CUT_TO = "## Without a shell\n", "## If the board itself is in doubt\n"


def plugin_text(text):
    for old, new in CHANGES:
        if text.count(old) != 1:
            raise ValueError("not found once in the skill: %r" % old[:60])
        text = text.replace(old, new)
    start, end = text.index(CUT_FROM), text.index(CUT_TO)
    if not start < end:
        raise ValueError("the section to leave out is not where it was")
    return text[:start] + text[end:]


if __name__ == "__main__":
    with open(SOURCE, encoding="utf-8") as f:
        text = plugin_text(f.read())
    with open(COPY, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote", os.path.normpath(COPY))
