"""ADK callbacks: round counting, showing the canvas to both agents, saving output.

- before_agent (Painter): starts a new round by adding 1 to the round counter
                          and writes a round header to the conversation log.
- before_model (both):    attaches the CURRENT canvas as a PNG image part,
                          so the multimodal model really sees the drawing.
- after_agent (Painter):  saves output/<run>/round_NNN.png (round_001.png, ...).
- after_model (Critic):   saves output/<run>/round_NNN_critique.md and adds
                          the score to the score history in session state;
                          then, if the Critic wrote "DECISION: STOP" but forgot
                          to call exit_loop, adds that exit_loop call. This also
                          keeps the final STOP review, which output_key skips
                          because that response also contains a tool call.
"""

from __future__ import annotations

import re
from pathlib import Path

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from .canvas import get_canvas
from .conversation_log import log
from .prompts import STATE_OUTPUT_DIR, STATE_ROUND, STATE_SCORE_HISTORY

DEFAULT_OUTPUT_ROOT = Path("output")
_STOP_PATTERN = re.compile(r"DECISION:\s*\**\s*STOP\b", re.IGNORECASE)
_SCORE_PATTERN = re.compile(r"SCORE:\s*(\d+(?:\.\d+)?)\s*/\s*10")


def round_filename(round_number: int, suffix: str) -> str:
    """File name with a 3-digit round number, e.g. round_001.png."""
    return f"round_{round_number:03d}{suffix}"


def _output_dir(ctx: CallbackContext) -> Path:
    configured = ctx.state.get(STATE_OUTPUT_DIR)
    return Path(configured) if configured else DEFAULT_OUTPUT_ROOT / ctx.session.id


def _round(ctx: CallbackContext) -> int:
    return int(ctx.state.get(STATE_ROUND, 1))


def start_new_round(callback_context: CallbackContext) -> None:
    """Painter before_agent_callback: each Painter turn starts a new round."""
    round_number = int(callback_context.state.get(STATE_ROUND, 0)) + 1
    callback_context.state[STATE_ROUND] = round_number
    get_canvas(callback_context.session.id)  # make sure the canvas exists
    log(_output_dir(callback_context), f"\n{'=' * 24} ROUND {round_number} {'=' * 24}")
    return None


# The model sees small images at low detail: at 200x200 a 6 px tree trunk or
# a missing cloud was easy to miss. The image sent to the model is therefore
# enlarged 3x (600x600, sharp pixel blocks). Saved PNG files stay 200x200.
MODEL_IMAGE_SCALE = 3
_SCALE_NOTE = (
    f"The image is shown enlarged {MODEL_IMAGE_SCALE}x for visibility; all "
    "coordinates refer to the 200x200 canvas (divide image pixels by "
    f"{MODEL_IMAGE_SCALE})."
)


def _canvas_part(callback_context: CallbackContext) -> types.Part:
    png = get_canvas(callback_context.session.id).to_png_bytes(scale=MODEL_IMAGE_SCALE)
    return types.Part(inline_data=types.Blob(mime_type="image/png", data=png))


def show_canvas_to_painter(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> LlmResponse | None:
    """Painter before_model_callback: attach the live canvas before every model call.

    The Painter can call several tools in one turn, and this runs before each
    of its model calls, so after drawing it always sees the updated canvas.
    """
    llm_request.contents.append(
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text=f"[Round {_round(callback_context)}] This is the CURRENT "
                    "canvas. Look at it before you decide what to draw next. " + _SCALE_NOTE
                ),
                _canvas_part(callback_context),
            ],
        )
    )
    return None


def show_canvas_to_critic(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> LlmResponse | None:
    """Critic before_model_callback: the painting is the Critic's only input.

    With include_contents="none", ADK would still pass on the Painter's last
    text message (its own description of what it drew). The Critic must judge
    the visual output, so the request contents are replaced by the canvas
    image alone. The Critic makes a single model call per round (exit_loop
    skips the follow-up call), so no tool history is lost.
    """
    llm_request.contents = []
    llm_request.contents.append(
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text=f"[Round {_round(callback_context)}] Here is the Painter's "
                    "canvas. Review it in the required format. " + _SCALE_NOTE
                ),
                _canvas_part(callback_context),
            ],
        )
    )
    return None


def save_round_image(callback_context: CallbackContext) -> None:
    """Painter after_agent_callback: save this round's picture as a PNG file."""
    output_dir = _output_dir(callback_context)
    path = output_dir / round_filename(_round(callback_context), ".png")
    get_canvas(callback_context.session.id).save(path)
    log(output_dir, f"🖼️  Saved {path}")
    return None


def save_critique(
    callback_context: CallbackContext, llm_response: LlmResponse
) -> LlmResponse | None:
    """Critic after_model_callback: write the review text to a Markdown file."""
    if not llm_response.content or not llm_response.content.parts:
        return None
    text = "".join(
        part.text for part in llm_response.content.parts if part.text and not part.thought
    ).strip()
    if not text:
        return None
    round_number = _round(callback_context)
    path = _output_dir(callback_context) / round_filename(round_number, "_critique.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(f"# Critic review, round {round_number}\n\n{text}\n")

    # Keep the score history so the Critic can see its earlier scores next round.
    match = _SCORE_PATTERN.search(text)
    if match:
        history = list(callback_context.state.get(STATE_SCORE_HISTORY) or [])
        history.append(float(match.group(1)))
        callback_context.state[STATE_SCORE_HISTORY] = history
    return None


def ensure_stop_calls_exit_loop(
    callback_context: CallbackContext, llm_response: LlmResponse
) -> LlmResponse | None:
    """Critic after_model_callback: carry out the Critic's own STOP decision.

    The Critic is told to write "DECISION: STOP" and then call exit_loop. In
    testing, Gemma often wrote STOP and ended its reply without the tool call,
    so the loop kept going. When the reply says STOP and has no exit_loop
    call, this adds one. ADK then runs the real built-in exit_loop tool, which
    escalates and ends the LoopAgent. The decision is still the Critic's;
    nothing is added when it decides CONTINUE.
    """
    content = llm_response.content
    if not content or not content.parts:
        return None
    text = "".join(part.text for part in content.parts if part.text and not part.thought)
    already_called = any(
        part.function_call and part.function_call.name == "exit_loop" for part in content.parts
    )
    if already_called or not _STOP_PATTERN.search(text):
        return None
    content.parts.append(types.Part(function_call=types.FunctionCall(name="exit_loop", args={})))
    log(
        _output_dir(callback_context),
        "  ⚙️  Critic wrote DECISION: STOP without calling exit_loop, so the exit_loop call was added.",
    )
    return llm_response
