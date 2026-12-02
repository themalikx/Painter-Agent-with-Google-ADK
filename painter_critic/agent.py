"""Painter/Critic multi-agent system built with Google ADK.

Structure:

    LoopAgent "painter_critic_loop"   (max_iterations = 30 rounds)
      ├── LlmAgent "painter"   draws with 6 tools, sees the canvas
      └── LlmAgent "critic"    sees the canvas, gives feedback, may call exit_loop

One loop iteration is one round: the Painter draws, then the Critic reviews.
The loop ends when the Critic calls ADK's built-in exit_loop tool, which
escalates and stops the LoopAgent, or after 30 rounds. No Python loop drives
the agents; ADK runs the rounds.

`root_agent` is exposed at module level, so `adk web .` (run from the project
root) finds this agent as the app "painter_critic".
"""

from __future__ import annotations

import os

from dotenv import load_dotenv
from google.adk.agents import LlmAgent, LoopAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.tools import exit_loop
from google.genai import types

from .callbacks import (
    ensure_stop_calls_exit_loop,
    save_critique,
    save_round_image,
    show_canvas_to_critic,
    show_canvas_to_painter,
    start_new_round,
)
from .prompts import MAX_ROUNDS, STATE_FEEDBACK, critic_instruction, painter_instruction
from .tools import PAINTER_TOOLS

load_dotenv()

LEHMUS_API_BASE = os.environ.get("LEHMUS_API_BASE", "https://api.lehmus-ai.oulu.fi/v1")
LEHMUS_MODEL_ID = os.environ.get("LEHMUS_MODEL_ID", "wnofibsjlomanbprgbdp")

# A single model request once hung for minutes. LiteLLM would wait 600 s by
# default, so each request now times out after 90 s and is retried up to 3 times.
REQUEST_TIMEOUT_MS = 90_000
REQUEST_ATTEMPTS = 3


def _generation_config(temperature: float) -> types.GenerateContentConfig:
    """Sampling temperature plus request timeout and retries (passed on to LiteLLM)."""
    return types.GenerateContentConfig(
        temperature=temperature,
        http_options=types.HttpOptions(
            timeout=REQUEST_TIMEOUT_MS,
            retry_options=types.HttpRetryOptions(attempts=REQUEST_ATTEMPTS),
        ),
    )


def _lehmus_model() -> LiteLlm:
    """Gemma4 26B MoE on Lehmus AI, reached through LiteLLM's OpenAI-compatible route."""
    api_key = os.environ.get("LEHMUS_API_KEY")
    if not api_key:
        raise RuntimeError(
            "LEHMUS_API_KEY is not set. Copy .env.example to .env and add the key."
        )
    return LiteLlm(
        model=f"openai/{LEHMUS_MODEL_ID}",
        api_base=LEHMUS_API_BASE,
        api_key=api_key,
    )


painter = LlmAgent(
    name="painter",
    model=_lehmus_model(),
    description="Draws and refines a digital painting on a 200x200 canvas using drawing tools.",
    instruction=painter_instruction,
    tools=PAINTER_TOOLS,
    # Only the current round (the Critic's review plus the Painter's own tool
    # calls) goes to the model. The full picture is always attached as an image.
    include_contents="none",
    generate_content_config=_generation_config(temperature=0.2),
    before_agent_callback=start_new_round,
    before_model_callback=show_canvas_to_painter,
    after_agent_callback=save_round_image,
)

critic = LlmAgent(
    name="critic",
    model=_lehmus_model(),
    description="Visually evaluates the painting and gives structured, actionable feedback.",
    instruction=critic_instruction,
    tools=[exit_loop],
    output_key=STATE_FEEDBACK,  # the review is passed to the Painter's next round
    include_contents="none",
    generate_content_config=_generation_config(temperature=0.0),
    before_model_callback=show_canvas_to_critic,
    # First save the review, then make sure a STOP decision really ends the loop.
    after_model_callback=[save_critique, ensure_stop_calls_exit_loop],
)

root_agent = LoopAgent(
    name="painter_critic_loop",
    description="Runs Painter -> Critic rounds until the Critic stops or 30 rounds pass.",
    sub_agents=[painter, critic],
    max_iterations=MAX_ROUNDS,
)
