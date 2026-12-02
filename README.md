# Assignment 3: Painter/Critic Agent with Google ADK

Two agents work together to make a digital painting. The **Painter** draws on a
200×200 canvas with drawing tools. The **Critic** looks at the actual rendered
image and gives structured feedback. The two take turns in rounds until the
Critic decides the painting is finished, or until 30 rounds have passed.

![Progression of the painting, one tile per round](docs/progression.png)

## Contents

1. [Subject prompt](#subject-prompt)
2. [How to run](#how-to-run)
3. [Submitted run: images and conversation log](#submitted-run-images-and-conversation-log)
4. [Design pattern and why](#design-pattern-and-why)
5. [Tools and why](#tools-and-why)
6. [Other design choices](#other-design-choices)
7. [Observations on the Painter's output images](#observations-on-the-painters-output-images)

## Subject prompt

> A peaceful sunset landscape. A sky gradient from deep purple at the top to
> warm orange and pink near the horizon. A large glowing orange-yellow sun,
> half set behind a range of dark purple mountains. A calm lake in the lower
> part of the picture that reflects the sun with shimmering horizontal orange
> lines. A dark silhouette of a tree with a trunk and a round crown on the left
> shore. A few soft pink clouds in the sky.

It is defined in [`painter_critic/prompts.py`](painter_critic/prompts.py) as
`SUBJECT_PROMPT`. A landscape fits the task well: it is made of large, clear
shapes, so progress shows from round to round, and each element can be
checked one at a time.

## How to run

You need Python 3.11 or newer, and access to the University of Oulu network or
VPN, because the Lehmus AI API is only reachable from there.

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt      # google-adk==2.14.1, litellm==1.109.1, ...
python -c "import google.adk; print(google.adk.__version__)"   # prints 2.14.1

cp .env.example .env                 # then put the Lehmus API key in .env
python main.py                       # full run: stops when the Critic says so, at most 30 rounds
python main.py --max-rounds 5        # optional shorter run
```

The key is read from `.env` (`LEHMUS_API_KEY`). `.env` is in `.gitignore`, so
the key is never committed.

Each run writes to a new folder, `output/run_YYYYMMDD_HHMMSS/`:

| File | Content |
|---|---|
| `round_001.png`, `round_002.png`, … | The canvas after the Painter's turn in each round |
| `round_001_critique.md`, … | The Critic's review of that round |
| `conversation_log.txt` | The full Painter ↔ Critic conversation: every tool call and its result, the Painter's replies, the Critic's reviews, and the stop |
| `progression.png` | All rounds side by side |

The same conversation is printed to the console during the run.

### Optional: run in ADK's web UI

The same agent also runs in ADK's built-in developer UI, which shows the
conversation in the browser:

```bash
adk web .                            # from the project root, with the venv active
```

1. Open <http://127.0.0.1:8000> and choose **`painter_critic`** in the
   top-left list.
2. Type any message, for example `Start painting.`, and send it. The
   `LoopAgent` then runs the rounds by itself.
3. The chat shows every Painter tool call and every Critic review. Click an
   event to see its details.
4. Images and reviews are saved to `output/<session id>/` (`round_001.png`,
   `round_001_critique.md`, …).

`main.py` is still the main way to run the project: it also writes the full
`conversation_log.txt` and builds `progression.png`. In the web UI the
conversation lives in the browser.

## Submitted run: images and conversation log

Everything from the submitted run is in
[`output/run_20261203_002231/`](output/run_20261203_002231/):

- **Images from every round:** [`round_001.png`](output/run_20261203_002231/round_001.png),
  [`round_002.png`](output/run_20261203_002231/round_002.png)
- **Full Painter ↔ Critic conversation log:**
  [`conversation_log.txt`](output/run_20261203_002231/conversation_log.txt). It has every
  tool call with its result, the Painter's replies, the Critic's complete
  reviews, and the stop.
- **The Critic's reviews as separate files:** `round_001_critique.md`,
  `round_002_critique.md`
- **Progression sheet:** [`progression.png`](output/run_20261203_002231/progression.png),
  also shown at the top of this README

The run finished after **2 rounds**. In round 2 the Critic marked every
checklist item YES with QUALITY 4/4, wrote `DECISION: STOP`, and the run
ended through `exit_loop`. (The Critic didn't call the tool itself this
time, so the safety net described below added the call; the conversation
log shows this with a `⚙️` line.)

| Round | Painter tool calls | Critic checklist (sky, sun, mountains, lake, tree, clouds) | Quality | Score | Decision |
|---|---|---|---|---|---|
| 1 | 9 | YES, YES, YES, **NO**, YES, **NO** | 2/4 | 5/10 | CONTINUE |
| 2 | 16 | all YES | 4/4 | 10/10 | **STOP** |

All 25 tool calls succeeded.

## Design pattern and why

**Pattern: Generator–Critic loop**, also called evaluator–optimizer or
iterative refinement. A generator (the Painter) produces something, an
evaluator (the Critic) judges it against the goal and gives feedback, and the
generator refines it. This repeats until the evaluator is satisfied or a
round limit is reached.

```
LoopAgent "painter_critic_loop"          (max_iterations = 30)
 ├── LlmAgent "painter"   tools: draw_rectangle, draw_circle, draw_line,
 │                               draw_polygon, fill_gradient, clear_canvas
 └── LlmAgent "critic"    tools: exit_loop   (ADK built-in)
```

Why this pattern:
- **It matches the task.** Draw, then review, then improve, then review again,
  with the reviewer deciding when to stop. A single agent that draws and then
  judges its own work tends to approve itself. Keeping two roles keeps the
  review honest.
- **ADK supports it directly.** A `LoopAgent` runs its sub-agents in order
  (Painter, then Critic), so one iteration is exactly one round.
  `max_iterations=30` sets the round limit. The Critic stops the loop with
  ADK's built-in **`exit_loop`** tool, which sets `escalate=True`, and the
  `LoopAgent` ends on that. No Python loop drives the agents: `main.py` calls
  `runner.run_async()` once, and its `async for` only logs the events ADK
  streams back. ADK 2.14.1 shows a `DeprecationWarning` for `LoopAgent`,
  which the assignment allows because the version is pinned.
- **Separate roles.** Each agent has its own instruction, tools and
  temperature:
  - The **Painter** knows it is *drawing*. It gets the subject, the coordinate
    system, the round number, the Critic's latest feedback and a list of
    everything already on the canvas. Its only way to act is through the
    drawing tools.
  - The **Critic** knows it is *evaluating visual output*. It must judge only
    what it sees in the image, not what the Painter claims. Its reply always
    has the same order: `OBSERVATION` (a factual description of the image
    with approximate pixel positions), then a `CHECKLIST` with a strict,
    measurable YES/NO test for each of the six required elements, then
    `QUALITY` (0–4), `SCORE` (YES count + quality), and `DECISION`. After that come `WHAT WORKS / WHAT TO CHANGE / NEXT
    STEPS`. Each next step names a tool, approximate coordinates and a hex
    colour, so the Painter can act on it directly. Its only tool is
    `exit_loop`, so it can stop the process but cannot draw.

Both agents use **Gemma4 26B MoE** on Lehmus AI (text and image input, tool
calling) through ADK's `LiteLlm` wrapper (`openai/<model-id>`).

| File | Purpose |
|---|---|
| [`painter_critic/agent.py`](painter_critic/agent.py) | Model setup, the two `LlmAgent`s and the `LoopAgent` (`root_agent`) |
| [`painter_critic/prompts.py`](painter_critic/prompts.py) | Subject prompt and the two instruction providers |
| [`painter_critic/tools.py`](painter_critic/tools.py) | The 6 drawing tools |
| [`painter_critic/canvas.py`](painter_critic/canvas.py) | The 200×200 Pillow canvas, one per session, protected by a lock, with a drawing history |
| [`painter_critic/callbacks.py`](painter_critic/callbacks.py) | Round counter, attaching the image, saving PNG and review files |
| [`painter_critic/conversation_log.py`](painter_critic/conversation_log.py) | Writes the conversation to the console and to `conversation_log.txt` |
| [`main.py`](main.py) | Creates the session, calls `runner.run_async` once, builds `progression.png` |

## Tools and why

The Painter has **six tools**. Each one draws many pixels per call, so
progress is visible every round; with single-pixel tools a painting would
need thousands of calls. Each tool matches a kind of shape in the subject:

| Tool | What it does | Why it's needed |
|---|---|---|
| `fill_gradient(x1, y1, x2, y2, start_color, end_color, vertical)` | Smooth two-colour gradient over a rectangle | The purple-to-orange **sky** and the colour of the **lake**. A sunset is mostly a gradient, which one tool call can draw. |
| `draw_polygon(points, color)` | Filled shape through any number of points | **Mountain ranges**, shorelines and uneven tree crowns. Shapes that rectangles and circles can't make. |
| `draw_circle(center_x, center_y, radius, color, filled)` | Filled or outlined circle | The **sun**, round **tree crowns**, and **clouds** made of overlapping circles |
| `draw_line(x1, y1, x2, color, width, y2=None)` | Straight line with a width | Thin details: the **shimmering reflection lines** on the water, tree trunks and branches |
| `draw_rectangle(x1, y1, x2, y2, color, filled)` | Filled or outlined rectangle | Solid blocks of colour: water areas, ground, tree trunks, covering mistakes |
| `clear_canvas(color)` | Erases everything | Starting over when a painting is beyond repair. The prompt says to use it only if the Critic asks for it. |

The Critic has one tool, ADK's built-in `exit_loop`, which it calls to stop
the drawing process.

How the tools are built:
- **Checked arguments.** Colours, radius, line width and the number of polygon
  points are validated. A bad call returns a readable error such as
  `"radius must be between 1 and 150 pixels."`, which the model can correct
  instead of crashing the run.
- **Forgiving about small model mistakes.** In test runs Gemma often:
  wrapped colours in extra quotes (`"\"#FFA500\""`, 185 failed calls in one
  run), left out `y2` for horizontal lines (116 failed calls), and dropped the
  last number of a polygon's point list (22 failed calls). The tools now
  strip quotes, treat a missing `y2` as a horizontal line (documented in the
  docstring), and drop an unpaired last number, because a polygon closes
  itself anyway. One run went from 301 failed calls out of 741 to 0 failed
  calls out of 39 in the submitted run.
- **Safe when tools run in parallel.** Gemma often asks for several tool calls
  in one response, and ADK can run them at the same time. Every change to the
  canvas happens inside a lock, so parallel calls can't overwrite each
  other's work.
- **The docstrings are the tool manual.** ADK builds each tool's schema from
  its signature and docstring, so every docstring explains the coordinate
  system and gives an example.

## Other design choices

**Both agents really see the canvas.** A `before_model_callback` on each agent
adds the current canvas to the request as a `google.genai.types.Part` with
`inline_data` (PNG). LiteLLM turns it into an OpenAI `image_url` message, so
Gemma gets the actual pixels, not a description. For the Painter this runs
before *every* model call in its turn, so after each batch of tool calls it
sees the updated picture and doesn't have to guess where things are.

**The image is enlarged 3× for the model.** At 200×200 the model missed small
details: it gave 10/10 to a painting whose tree had lost its trunk and which
had only one cloud. The copy sent to the model is therefore enlarged to
600×600 with nearest-neighbour resampling (sharp pixel blocks, nothing
invented), and the request text says that coordinates refer to the 200×200
canvas. Tested on the same image, the Critic then answered "tree: NO,
clouds: NO" (4/10) instead of 10/10. The saved PNG files stay 200×200.

**The Critic's checks are measurable.** Vague checks like "the sun is
partially visible" were ticked YES for a thin sliver of sun. Each check now
names something the Critic can measure in the image. For example: the sun is
a half-disc about 40–70 px wide sitting in a gap between the mountains; at
least 4 reflection lines centred within about 15 px of the sun's centre; a
trunk at least about 4×10 px below a wider crown; 2–4 cloud clusters that are
wider than tall. QUALITY starts at 4 and loses a point for each problem from
a fixed list: an element not recognisable at thumbnail size, an element
hidden by another, stray shapes, an unbalanced layout. The Critic's only
input about the painting is the **image itself**. It does not see the
Painter's drawing log, and its `before_model_callback` replaces the request
contents with just the canvas image and a one-line note. Without that, ADK
would pass on the Painter's last message (its own description of what it
drew), even with `include_contents="none"`. So the Critic's feedback is based
purely on the visual output, and it estimates coordinates for its next steps
from the image. Before the
full runs, the stricter Critic was tested on saved images: it gave CONTINUE
to three earlier paintings that the old Critic had rated 10/10, and STOP to
a reference painting drawn with the same six tools. The Painter's layering
recipe uses the same targets (sun in a valley, reflection centred on the
sun's x, trunk before crown, clouds as clusters of 3 circles), so the
Painter knows how to pass each check.

**The Painter knows what is already on the canvas.** Every successful tool call
adds a line to the canvas's drawing history, for example
`filled circle centre (100, 120) r=25 in #FFD700`. The Painter's instruction
includes this numbered history, so it can change a specific shape at its
exact coordinates. Together with the image this gives the Painter both what
the canvas looks like and how it was drawn.

**The Painter knows how to layer.** Its instruction has a 7-step layering
recipe: sky → sun centred on the horizon → water drawn *over* the sun's lower
half → mountains → reflection → tree → clouds. A hard rule says that after
redrawing the sun it must redraw the water, mountains and reflection. The
Critic knows the same order and says which layers must be redrawn when it
suggests a change. Without this, one test run spent 27 rounds unable to fix
a sun that showed on the water.

**Feedback goes through session state.** The Critic has
`output_key="critic_feedback"`. The Painter's instruction is an ADK
`InstructionProvider`, a function of session state, so each round it includes
the newest feedback. The Critic's instruction also includes its own previous
feedback, so it can check whether the Painter followed it, and its score
history (kept in session state by a callback).

**Small, focused prompts.** Both agents use `include_contents="none"`. The image
already shows the full picture, so older chat history would only add tokens.
Each request has the instruction, the current turn and the current image.

**Clear stopping rule.** The Critic decides STOP only when all six checklist
items are YES and QUALITY is 4/4 (10/10). It then writes `DECISION: STOP` and
calls `exit_loop`. Otherwise the run ends at 30 rounds. The bar is high on
purpose: with a lower bar (7/10) the Critic stopped after only 2 rounds, which
shows little iterative improvement.

**Making sure a STOP decision really stops the loop.** In testing, Gemma often
wrote `DECISION: STOP` and then ended its reply *without* calling
`exit_loop`, so the loop kept going. A second `after_model_callback` on the
Critic, `ensure_stop_calls_exit_loop`, handles this: if the reply says
`DECISION: STOP` but has no `exit_loop` call, it adds that call. ADK then runs
the real built-in `exit_loop` tool, which escalates and ends the `LoopAgent`.
It never adds a call when the Critic decides CONTINUE, so the decision stays
the Critic's. Each time it steps in, the conversation log says so with a `⚙️`
line. In the submitted run it stepped in once, in round 2. In earlier runs
with the same mechanism the Critic sometimes called `exit_loop` itself.

**Requests that hang don't freeze the run.** In one test run a single model
request hung for minutes; LiteLLM's default would wait 600 s. Each request now
has a 90 s timeout and up to 3 attempts, set through ADK's
`GenerateContentConfig.http_options`, which ADK passes on to LiteLLM.

**Low temperatures.** Painter 0.2 and Critic 0.0, so edits stay small and
scores stay consistent between rounds.

**Saving the final review.** When the Critic stops, its response contains both
the review text and the `exit_loop` call. ADK's `output_key` doesn't save text
from a response that contains a function call, so an `after_model_callback`
writes every review to `round_NNN_critique.md`, including the last one.

## Observations on the Painter's output images

### The submitted run (2 rounds)

**What went well**
- **The final painting is clear and has every element of the subject:** a
  smooth purple-to-orange sky, a large sun half set in a valley between two
  dark mountain peaks, a dark lake with 5 orange reflection lines centred
  under the sun that get shorter further down, a tree with a trunk and a
  round crown on the left shore, and two puffy pink cloud clusters.
- **The round 1 → 2 change is exactly what the Critic asked for.** After round
  1 it marked the lake and the clouds NO and wrote: "The clouds are missing;
  the single pink circle looks like a moon" and "The reflection lines are too
  few and too long/blocky". Its next steps were to "replace the single pink
  circle with 2-3 pink cloud clusters using overlapping circles" and to "add
  more horizontal orange reflection lines … directly beneath the sun, making
  them shorter as they move further from the center". In round 2 the Painter
  did both: it replied "I have improved the painting by adding two clusters
  of soft pink clouds in the sky to replace the single lonely circle. I also
  added several more horizontal orange reflection lines …". The Critic then
  marked every check YES.
- **The Critic judged only from the image.** Its OBSERVATION describes pixel
  positions it read from the picture, for example "a peak on the left
  (around x=50) and a peak on the right (around x=170), creating a valley
  for the sun" and "5 orange horizontal lines of varying lengths centered
  under the sun".
- **Round 1 was already good.** The layering recipe meant that the sky, the
  half-set sun, the mountains and the tree passed their checks in the first
  round. That is why only one improvement round was needed.

**What went wrong or could be better**
- **Only one improvement step.** Because round 1 was already close, the run
  shows one visible improvement instead of a long series. In three runs with
  the final code, two stopped after 2 rounds and one ran 14 rounds (see the
  next section for why that one was not used).
- **Small flaws remain.** A small mountain peak touches the sun's disc, the
  tree trunk is thin, and the lake is one flat colour. The Critic gave 4/4
  quality anyway, so it is still a little generous.
- **The Critic wrote STOP but did not call `exit_loop`**, so the safety net
  had to add the call.
- **Results change between runs.** The model's output is not deterministic,
  so running the code again will produce a different picture and a different
  number of rounds.

### What we learned in development (earlier full runs, not submitted)

1. **The Critic would not stop.** With "STOP only at ≥ 8 and be demanding",
   it gave 8–8.5/10 several times and still wrote CONTINUE, so two full runs
   went all 30 rounds. Moving the decision right after the checklist, before
   the critique, made its decisions consistent with its own checklist.
2. **More rounds can make the picture worse.** In a 30-round run the best
   picture appeared around rounds 20–24. Later the Painter erased the
   reflection and drew the sun over the mountains. Stopping on time matters
   as much as improving.
3. **Without memory the Painter kept starting over.** It only saw the image,
   so it guessed coordinates again and repainted whole areas. The drawing
   history in its prompt made its edits precise.
4. **Small model mistakes in tool calls broke whole runs.** In one run 41% of
   the Painter's tool calls failed (quoted colours, missing `y2`), so it
   couldn't carry out the feedback and the score stayed around 4–6. The
   forgiving tools fixed this.
5. **Layer order is domain knowledge the model lacks.** The Painter kept
   drawing the sun as a full circle on top of everything, and the Critic even
   suggested "draw a larger sun". Both prompts now explain the layer order.
6. **Saying STOP is not calling STOP.** The Critic often wrote STOP without
   calling `exit_loop`, hence `ensure_stop_calls_exit_loop`.
7. **A low bar gives a short story.** At 7/10 the Critic stopped after 2
   rounds. Raising the bar to 10/10 gave three rounds with a visible change in
   each.
8. **Vague checks give generous scores.** With checks like "partially
   visible", the Critic gave 10/10 to a thin sliver of sun, a tree without a
   trunk and clouds that were separate balls. Measurable checks fixed this.
9. **The model couldn't see small details.** At 200×200 the Critic missed a
   missing trunk and a missing cloud. Sending a 3× enlarged copy fixed it.
10. **One hung request froze a whole run.** Hence the 90 s timeout with
    retries.
11. **The Critic must see only the image.** Even with `include_contents="none"`,
    ADK passed the Painter's own description of its drawing to the Critic.
    The Critic's request is now cut down to the image alone.
12. **The Critic still has blind spots.** In one 14-round run with the final
    code, the Painter spent many rounds on the clouds and then, in the last
    round, painted a flat purple block over the top of the sky, covering the
    gradient. The Critic still answered "sky gradient: YES" and gave 10/10.
    That run was not submitted, but it shows that a vision model can miss a
    large, obvious regression.
