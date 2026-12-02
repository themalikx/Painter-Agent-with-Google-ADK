"""ADK callbacks: round counting, showing the canvas to both agents, saving output.

- before_agent (Painter): starts a new round by adding 1 to the round counter.
- before_model (both):    attaches the CURRENT canvas as a PNG image part,
                          so the multimodal model really sees the drawing.
- after_agent (Painter):  saves output/<run>/round_NN.png.
- after_model (Critic):   saves output/<run>/round_NN_critique.md. This also
                          keeps the final STOP review, which output_key skips
                          because that response also contains a tool call.
"""

from __future__ import annotations

from pathlib import Path

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from .canvas import get_canvas
from .prompts import STATE_OUTPUT_DIR, STATE_ROUND

DEFAULT_OUTPUT_ROOT = Path("output")


def _output_dir(ctx: CallbackContext) -> Path:
    configured = ctx.state.get(STATE_OUTPUT_DIR)
    return Path(configured) if configured else DEFAULT_OUTPUT_ROOT / ctx.session.id


def _round(ctx: CallbackContext) -> int:
    return int(ctx.state.get(STATE_ROUND, 1))


def start_new_round(callback_context: CallbackContext) -> None:
    """Painter before_agent_callback: each Painter turn starts a new round."""
    callback_context.state[STATE_ROUND] = int(callback_context.state.get(STATE_ROUND, 0)) + 1
    get_canvas(callback_context.session.id)  # make sure the canvas exists
    return None


def _canvas_part(callback_context: CallbackContext) -> types.Part:
    png = get_canvas(callback_context.session.id).to_png_bytes()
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
                    "canvas (200x200). Look at it before you decide what to draw next."
                ),
                _canvas_part(callback_context),
            ],
        )
    )
    return None


def show_canvas_to_critic(
    callback_context: CallbackContext, llm_request: LlmRequest
) -> LlmResponse | None:
    """Critic before_model_callback: attach the painting it has to review."""
    llm_request.contents.append(
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text=f"[Round {_round(callback_context)}] Here is the Painter's "
                    "canvas. Review it in the required format."
                ),
                _canvas_part(callback_context),
            ],
        )
    )
    return None


def save_round_image(callback_context: CallbackContext) -> None:
    """Painter after_agent_callback: save this round's picture as a PNG file."""
    path = _output_dir(callback_context) / f"round_{_round(callback_context):02d}.png"
    get_canvas(callback_context.session.id).save(path)
    print(f"\n🖼️  Saved {path}")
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
    path = _output_dir(callback_context) / f"round_{round_number:02d}_critique.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(f"# Critic review, round {round_number}\n\n{text}\n")
    return None
