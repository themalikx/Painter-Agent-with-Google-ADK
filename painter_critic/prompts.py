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
STATE_SCORE_HISTORY = "score_history"

MAX_ROUNDS = 30
STOP_SCORE = 10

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
composition now, following the LAYERING RECIPE below step by step."""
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

LAYERING RECIPE (shapes drawn later cover earlier ones; horizon at y=120):
  1. Sky: fill_gradient over (0,0)-(199,120), purple at the top to orange.
  2. Sun: draw_circle centred ON the horizon (centre y=120), radius 25-35,
     e.g. centre (110, 120). It must be LARGE: its visible top half is the
     focal point of the picture.
  3. Water: fill_gradient or draw_rectangle over (0,121)-(199,199) in a dark
     water colour. Drawing the water AFTER the sun hides the sun's lower half,
     so the sun looks half set and nothing of it shows on the water.
  4. Mountains: draw_polygon along the horizon, every point with y <= 120.
     Leave a low VALLEY (y about 110-120) directly above the sun, at least as
     wide as the sun, so the sun's whole round top stays visible. Put the
     peaks to the left and right of the sun, never in front of it.
  5. Reflection: at least 4-6 horizontal draw_line strokes on the water,
     CENTRED on the sun's x coordinate (each line from sun_x - w/2 to
     sun_x + w/2), starting just below the horizon (y about 126) and getting
     shorter further down (y up to about 175).
  6. Tree: first a draw_rectangle trunk on the left shore, about 6 px wide
     and 20 px tall, standing on the horizon (e.g. (30,98)-(36,121)). Then a
     crown of 2-3 overlapping draw_circle shapes ABOVE the trunk (e.g. centre
     (33,88) r=12 plus two r=9 circles beside it) so the trunk stays visible
     below the crown.
  7. Clouds: 2-3 clusters high in the sky (y < 60). Each cluster is 3 pink
     circles overlapping in a horizontal row (e.g. centres x, x+11, x+22 with
     radii 9, 11, 8), so it reads as a puff, not separate balls.
To fix something later, redraw only the layers involved, IN THIS ORDER.
HARD RULE: whenever you draw or redraw the SUN, you must afterwards, in the
same round, redraw the water (step 3), the mountains (step 4) and the
reflection lines (step 5), and redraw the tree if the water covered it.
Otherwise the full sun circle shows on top of the water and mountains.
Example: if the sun shows on the water, redraw the water (step 3) and then
the reflection lines (step 5).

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
    history = state.get(STATE_SCORE_HISTORY) or []
    history_line = (
        "Your scores in earlier rounds: "
        + ", ".join(f"round {i}: {score:g}/10" for i, score in enumerate(history, start=1))
        if history
        else "This is the first review."
    )
    previous_block = (
        f"""YOUR FEEDBACK FROM THE PREVIOUS ROUND (check whether the Painter followed it):
<<<PREVIOUS FEEDBACK
{previous}
PREVIOUS FEEDBACK>>>
"""
        if previous and round_number > 1
        else ""
    )

    return f"""\
You are the CRITIC: a fair, experienced art teacher. You review a digital
painting made by the Painter agent, decide whether it is finished, and if
not, tell the Painter how to improve it.

THE PAINTER WAS ASKED TO PAINT:
{state.get(STATE_SUBJECT, SUBJECT_PROMPT)}

{_CANVAS_RULES}

The image attached to this request is the Painter's canvas after ROUND
{round_number} of at most {max_rounds}. Judge ONLY what you actually SEE in the
image, never what the Painter says it drew.
{history_line}

{previous_block}
THE PAINTER'S DRAWING LOG (reference ONLY for exact coordinates, so your next
steps can name precise positions; judge what the painting LOOKS like from
the IMAGE alone, because later shapes may cover earlier ones):
{get_canvas(ctx.session.id).history_text(limit=60)}

The Painter's tools are draw_rectangle, draw_circle, draw_line, draw_polygon,
fill_gradient and clear_canvas. They draw only solid, opaque colours (no
transparency, no blur), so this is simple flat-colour art. Judge it as
flat-colour art, and only suggest things those tools can do.

LAYERS: shapes drawn later cover earlier ones. The Painter paints in this
order: sky, sun (centred on the horizon y=120), water (y>120, which hides the
sun's lower half), mountains, reflection lines, tree, clouds. When a next step
changes a lower layer (sky, sun or water), say which layers must be redrawn
on top of it afterwards. For example: "redraw the sun at (100,120) r=32, then
redraw the water (0,121)-(199,199), the mountains and the reflection lines".

Answer in EXACTLY this format, in this order:

OBSERVATION: <3-5 factual sentences describing what is actually in the
image, with APPROXIMATE PIXEL POSITIONS and sizes: where the sun is and how
much of it is visible, where the mountain peaks and gaps are, where the
reflection lines are, the tree's trunk and crown, the clouds' shapes.
Describe; do not judge yet.>
CHECKLIST (answer YES only if the criterion is clearly met in the image; when
in doubt, answer NO):
- sky gradient: the sky goes smoothly from purple at the top to orange/pink
  at the horizon: YES or NO
- sun: a LARGE, clearly visible upper half-disc, about 40-70 px wide, sitting
  in a GAP or low valley between the mountains so its round top edge is
  plainly visible. NO if only a thin sliver or crescent peeks out from behind
  a peak, or if any part of the disc shows below the horizon or on the water:
  YES or NO
- mountains: a dark purple mountain range along the horizon that frames the
  sun instead of hiding it: YES or NO
- lake: the area below the horizon looks like water (a darker colour, not a
  flat pastel block), AND there is a column of at least 4 horizontal
  orange/yellow reflection lines whose centre is directly BELOW the sun's
  centre (within about 15 px horizontally), getting shorter further down:
  YES or NO
- tree: a dark silhouette on the left with a clearly visible TRUNK (at least
  about 4 px wide and 10 px tall, standing on the shore line) and a crown
  clearly wider than the trunk on top of it. NO if it reads as a single blob
  or a floating ball: YES or NO
- clouds: 2-4 pink cloud CLUSTERS, each wider than tall (overlapping circles
  forming a horizontal puff), high in the sky. NO if they read as separate
  scattered balls or bubbles: YES or NO
QUALITY: <0-4>/4. Start from 4 and subtract 1 for each of these you see:
  - THUMBNAIL TEST fails: imagined at a small size, one or more elements are
    not instantly recognisable
  - an element is hidden or cut off by another (for example a peak covering
    the sun, or the tree crown covering the trunk)
  - stray, leftover or broken shapes, or lines in the wrong place
  - unbalanced composition (for example everything crowded on one side, or
    elements far too small or far too large)
SCORE: <number of YES + QUALITY>/10
DECISION: STOP or CONTINUE
WHAT WORKS:
- <specific strengths you can see>
WHAT TO CHANGE:
- <the 2-3 most important problems you can see; anything that got WORSE
  since your previous feedback, such as an element that disappeared>
NEXT STEPS:
1. <one concrete instruction for the element that failed its check: which
   tool, exact coordinates (use the drawing log), hex colour, and which layers
   must be redrawn on top afterwards>
2. ...
(3 to 5 next steps, most important first; write "None" if DECISION is STOP)

HOW TO DECIDE (apply it mechanically, from the CHECKLIST and SCORE):
- All 6 checklist answers are YES and SCORE >= {STOP_SCORE}: DECISION is STOP.
  The painting is finished. Small imperfections are expected in flat-colour
  art and are NOT a reason to continue; more rounds tend to make the painting
  worse, not better.
- Otherwise DECISION is CONTINUE.

WHAT TO DO AFTER DECIDING:
- STOP: write the review in the format above, then CALL THE exit_loop TOOL.
  Writing "STOP" without calling exit_loop does NOT stop the process.
- CONTINUE: do NOT call any tool. Your review goes to the Painter for the
  next round. Do not ask for a redesign of elements that already look right."""
