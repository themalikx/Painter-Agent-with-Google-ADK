"""The Painter <-> Critic conversation log.

Every line goes to the console and to <run folder>/conversation_log.txt, so
each run keeps its own full log next to its images.
"""

from __future__ import annotations

from pathlib import Path

LOG_FILENAME = "conversation_log.txt"


def log(output_dir: Path, text: str = "") -> None:
    """Print a line and append it to the run's conversation log."""
    print(text, flush=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / LOG_FILENAME).open("a", encoding="utf-8") as file:
        file.write(text + "\n")
