"""Create the single-file AWS Console template without any user data or secrets."""

from pathlib import Path
import sys
import textwrap


def render():
    root = Path(__file__).parent
    core = (root / "mailbox_api.py").read_text(encoding="utf-8")
    handler = (
        (root / "aws_handler.py")
        .read_text(encoding="utf-8")
        .replace("from mailbox_api import exchange, Declined", "")
    )
    code = core + "\n" + handler
    compile(code, "index.py", "exec")
    template = (root / "template.yaml").read_text(encoding="utf-8")
    probe = (root / "probe.py").read_text(encoding="utf-8")
    compile(probe, "index.py", "exec")
    template = template.replace(
        "        # GENERATED_PROBE", textwrap.indent(probe, "        ")
    )
    return template.replace(
        "        # GENERATED_HANDLER", textwrap.indent(code, "        ")
    )


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(render(), encoding="utf-8", newline="\n")
