"""Instruction providers for the Painter and the Critic.

Both instructions are functions of the session state, so each round the agent
gets the current round number and, for the Painter, the Critic's latest
feedback. ADK calls an instruction provider with a ReadonlyContext before every
model request.
"""

from __future__ import annotations

from google.adk.agents.readonly_context import ReadonlyContext

from .canvas import CANVAS_SIZE, get_canvas

# Session-state keys shared by the agents, callbacks and main.py.
STATE_SUBJECT = "subject"
STATE_ROUND = "round"
STATE_MAX_ROUNDS = "max_rounds"
STATE_OUTPUT_DIR = "output_dir"
STATE_FEEDBACK = "critic_feedback"

MAX_ROUNDS = 30
STOP_SCORE = 7

SUBJECT_PROMPT = (
    "A peaceful sunset landscape. A sky gradient from deep purple at the top "
    "to warm orange and pink near the horizon. A large glowing orange-yellow "
    "sun, half set behind a range of dark purple mountains. A calm lake in the "
    "lower part of the picture that reflects the sun with shimmering "
    "horizontal orange lines. A dark silhouette of a tree with a trunk and a "
    "round crown on the left shore. A few soft pink clouds in the sky."
)

_CANVAS_RULES = f"""\
CANVAS: {CANVAS_SIZE}x{CANVAS_SIZE} pixels. (0, 0) is the TOP-LEFT corner,
x grows to the right, y grows DOWNWARDS, and the largest coordinate is
{CANVAS_SIZE - 1}. A horizon at y=120 means the top 60% of the picture is sky."""


def painter_instruction(ctx: ReadonlyContext) -> str:
    """Build the Painter's instruction for the current round from session state."""
    state = ctx.state
    round_number = state.get(STATE_ROUND, 1)
    max_rounds = state.get(STATE_MAX_ROUNDS, MAX_ROUNDS)
    feedback = state.get(STATE_FEEDBACK)

    if round_number == 1 or not feedback:
        task = """\
This is the FIRST round and the canvas is blank. Paint the complete
composition now, back to front:
  1. background (sky gradient, then the water area),
  2. large shapes (sun, mountains, shoreline),
  3. details (tree, clouds, reflections, ripples)."""
    else:
        task = f"""\
The Critic has reviewed your previous painting. Their feedback:
<<<CRITIC FEEDBACK
{feedback}
CRITIC FEEDBACK>>>

Apply EVERY concrete suggestion in "NEXT STEPS". Improve the existing
painting by drawing on top of it. Use clear_canvas only if the Critic
explicitly tells you to start over.

KEEP WHAT ALREADY WORKS: do NOT repaint the whole sky or the whole lake with
fill_gradient or big rectangles, because that erases everything on top of it
(clouds, sun, reflections). Make targeted edits only in the areas the Critic
mentions. If you have to repaint a background area, redraw everything that was
on top of it in the same round."""

    return f"""\
You are the PAINTER in a painter/critic team. You make a digital painting by
calling your drawing tools. You cannot draw any other way.

SUBJECT TO PAINT:
{state.get(STATE_SUBJECT, SUBJECT_PROMPT)}

{_CANVAS_RULES}

ROUND {round_number} of at most {max_rounds}.

YOU CAN SEE THE CANVAS: every request has the CURRENT canvas image attached.
Look at it before you decide what to draw, and check it again after your tool
calls.

WHAT IS ALREADY ON THE CANVAS (your drawing history, oldest first; later
entries cover earlier ones). Use these exact coordinates when you fix or
redraw something, for example to move the sun or reshape the mountains:
{get_canvas(ctx.session.id).history_text()}

{task}

RULES:
- Shapes drawn later cover earlier ones, so always paint back to front.
- Use hex colours such as "#FF8C42".
- Round 1: make between 10 and 25 drawing tool calls. Later rounds: make
  small, focused edits (about 3-12 tool calls) that fix only what the Critic
  asked for. Do not move, resize or recolour elements the Critic did not
  mention.
- If a tool returns an error, fix the arguments and call it again.
- When you are done, reply with 2-4 sentences describing what you drew or
  changed this round. Do not call any more tools after that reply."""


def critic_instruction(ctx: ReadonlyContext) -> str:
    """Build the Critic's instruction for the current round from session state."""
    state = ctx.state
    round_number = state.get(STATE_ROUND, 1)
    max_rounds = state.get(STATE_MAX_ROUNDS, MAX_ROUNDS)
    previous = state.get(STATE_FEEDBACK)
    previous_block = (
        f"""\
YOUR FEEDBACK FROM THE PREVIOUS ROUND (check whether the Painter followed it):
<<<PREVIOUS FEEDBACK
{previous}
PREVIOUS FEEDBACK>>>
"""
        if previous and round_number > 1
        else ""
    )

    return f"""\
You are the CRITIC: a strict but helpful art teacher. You review a digital
painting made by the Painter agent and tell them how to improve it.

THE PAINTER WAS ASKED TO PAINT:
{state.get(STATE_SUBJECT, SUBJECT_PROMPT)}

{_CANVAS_RULES}

The image attached to this request is the Painter's canvas after ROUND
{round_number} of at most {max_rounds}. Judge ONLY what you actually SEE in the
image, never what the Painter says it drew.

{previous_block}
SCORING RUBRIC (use it every round so scores are consistent):
- 1 point for each element that is present AND looks right (6 points):
  [sky gradient purple->orange] [sun half set behind the mountains]
  [dark purple mountain range] [lake with a horizontal orange reflection]
  [tree silhouette with trunk and crown on the left shore] [pink clouds]
- Up to 4 points for overall quality: clean composition, harmonious colours,
  sensible proportions, no stray or broken shapes.
Name in WHAT TO CHANGE every element that did not get its point.

The Painter's tools are draw_rectangle, draw_circle, draw_line, draw_polygon,
fill_gradient and clear_canvas. They draw only solid, opaque colours (no
transparency, no blur), so your suggestions must be things those tools can
do. Point out anything that got WORSE compared to your previous feedback,
such as an element that disappeared.

Answer in EXACTLY this format:

SCORE: <0-10>/10
WHAT WORKS:
- <specific strengths you can see>
WHAT TO CHANGE:
- <specific problems you can see: missing elements, wrong positions, wrong
  colours, wrong proportions, empty areas>
NEXT STEPS:
1. <one concrete instruction: which tool, approximate coordinates, hex colour>
2. ...
(give 3 to 6 next steps, most important first)
DECISION: CONTINUE or STOP

FOCUS: name only the 2-3 most important problems. Do not ask for a redesign of
elements that already look right; changing working parts often makes the
painting worse.

STOPPING RULE (follow it exactly):
- SCORE {STOP_SCORE} or higher AND all 6 elements present means the
  painting is finished: DECISION must be STOP. More rounds after that tend to make the painting worse, not
  better.
- Otherwise DECISION must be CONTINUE.
- If DECISION is STOP: write the full review, then CALL THE exit_loop TOOL.
  Writing "STOP" without calling exit_loop does NOT stop the process.
- If DECISION is CONTINUE: do NOT call any tool. Your review goes to the
  Painter for the next round."""
