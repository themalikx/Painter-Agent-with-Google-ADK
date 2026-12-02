"""Run the Painter/Critic system once and save every round's painting.

    python main.py                  # up to 30 rounds (the assignment maximum)
    python main.py --max-rounds 5   # shorter run for testing

The script makes ONE runner.run_async() call. ADK's LoopAgent runs all the
rounds; the `async for` below only prints the events ADK streams back. At the
end the script builds progression.png, a grid of all saved rounds.
"""

from __future__ import annotations

import argparse
import asyncio
import math
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from google.adk.runners import InMemoryRunner
from google.genai import types
from PIL import Image, ImageDraw

load_dotenv()

from painter_critic.agent import root_agent  # noqa: E402  (needs .env loaded first)
from painter_critic.prompts import (  # noqa: E402
    MAX_ROUNDS,
    STATE_MAX_ROUNDS,
    STATE_OUTPUT_DIR,
    STATE_ROUND,
    STATE_SUBJECT,
    SUBJECT_PROMPT,
)

APP_NAME = "painter_critic"
USER_ID = "student"
THUMB_SIZE = 200
GRID_COLUMNS = 5
LABEL_HEIGHT = 18


def _print_event(event) -> None:
    """Print a short, readable line for each ADK event."""
    if not event.content or not event.content.parts:
        return
    for call in event.get_function_calls():
        args = ", ".join(f"{k}={v}" for k, v in (call.args or {}).items())
        print(f"  🔧 {event.author} -> {call.name}({args})")
    text = "".join(p.text for p in event.content.parts if p.text and not p.thought).strip()
    if text:
        banner = "🎨 PAINTER" if event.author == "painter" else "🧐 CRITIC"
        print(f"\n{banner}:\n{text}\n")
    if event.actions.escalate:
        print("🛑 Critic called exit_loop: the drawing process has stopped.")


def build_progression_sheet(output_dir: Path) -> Path | None:
    """Put all round_NN.png images side by side in one labelled grid."""
    frames = sorted(output_dir.glob("round_[0-9][0-9].png"))
    if not frames:
        return None
    columns = min(GRID_COLUMNS, len(frames))
    rows = math.ceil(len(frames) / columns)
    cell_h = THUMB_SIZE + LABEL_HEIGHT
    sheet = Image.new("RGB", (columns * THUMB_SIZE, rows * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    for index, frame in enumerate(frames):
        x, y = (index % columns) * THUMB_SIZE, (index // columns) * cell_h
        with Image.open(frame) as image:
            sheet.paste(image.convert("RGB").resize((THUMB_SIZE, THUMB_SIZE)), (x, y + LABEL_HEIGHT))
        draw.text((x + 4, y + 3), frame.stem.replace("_", " "), fill="black")
    path = output_dir / "progression.png"
    sheet.save(path)
    return path


async def main(max_rounds: int) -> None:
    root_agent.max_iterations = max_rounds
    output_dir = Path("output") / datetime.now().strftime("run_%Y%m%d_%H%M%S")
    output_dir.mkdir(parents=True, exist_ok=True)

    runner = InMemoryRunner(agent=root_agent, app_name=APP_NAME)
    session = await runner.session_service.create_session(
        app_name=APP_NAME,
        user_id=USER_ID,
        state={
            STATE_SUBJECT: SUBJECT_PROMPT,
            STATE_ROUND: 0,
            STATE_MAX_ROUNDS: max_rounds,
            STATE_OUTPUT_DIR: str(output_dir),
        },
    )

    print(f"Subject: {SUBJECT_PROMPT}\nMax rounds: {max_rounds}\nOutput: {output_dir}\n")
    kickoff = types.Content(
        role="user",
        parts=[types.Part.from_text(text=f"Paint this subject: {SUBJECT_PROMPT}")],
    )

    # One call: ADK's LoopAgent runs the Painter -> Critic rounds.
    async for event in runner.run_async(
        user_id=USER_ID, session_id=session.id, new_message=kickoff
    ):
        _print_event(event)

    final = await runner.session_service.get_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session.id
    )
    rounds = final.state.get(STATE_ROUND, 0) if final else 0
    sheet = build_progression_sheet(output_dir)
    print(f"\n✅ Finished after {rounds} round(s). Images are in {output_dir}")
    if sheet:
        print(f"   Progression sheet: {sheet}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Painter/Critic agents with Google ADK")
    parser.add_argument(
        "--max-rounds",
        type=int,
        default=MAX_ROUNDS,
        help=f"maximum number of Painter+Critic rounds (1-{MAX_ROUNDS}, default {MAX_ROUNDS})",
    )
    args = parser.parse_args()
    if not 1 <= args.max_rounds <= MAX_ROUNDS:
        parser.error(f"--max-rounds must be between 1 and {MAX_ROUNDS}")
    asyncio.run(main(args.max_rounds))
