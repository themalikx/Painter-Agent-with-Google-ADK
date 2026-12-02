# Assignment 3: Painter/Critic Agent with Google ADK

Two agents work together to make a digital painting. The **Painter** draws on a
200×200 canvas with drawing tools. The **Critic** looks at the actual rendered
image and gives structured feedback. The two take turns in rounds until the
Critic decides the painting is finished, or until 30 rounds have passed.

![Progression of the painting](docs/progression.png)

## Subject prompt

> A peaceful sunset landscape. A sky gradient from deep purple at the top to
> warm orange and pink near the horizon. A large glowing orange-yellow sun,
> half set behind a range of dark purple mountains. A calm lake in the lower
> part of the picture that reflects the sun with shimmering horizontal orange
> lines. A dark silhouette of a tree with a trunk and a round crown on the left
> shore. A few soft pink clouds in the sky.

It is defined in [`painter_critic/prompts.py`](painter_critic/prompts.py) as `SUBJECT_PROMPT`.

## How to run

Requirements: Python 3.11 or newer, and access to the University of Oulu
network or VPN, because the Lehmus AI API is only reachable from there.

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -c "import google.adk; print(google.adk.__version__)"   # prints 2.14.1

cp .env.example .env                 # then put the Lehmus API key in .env
python main.py                       # full run, at most 30 rounds
python main.py --max-rounds 5        # optional shorter run
```

Each run writes to a new folder, `output/run_YYYYMMDD_HHMMSS/`:

| File | Content |
|---|---|
| `round_01.png`, `round_02.png`, … | The canvas after the Painter's turn in each round |
| `round_01_critique.md`, … | The Critic's review of that round |
| `progression.png` | All rounds side by side, to show the progression |

The console prints every tool call the Painter makes and every review the
Critic writes.

## Results

The submitted run is
[`output/run_20261202_224543/`](output/run_20261202_224543/), with its log in
[`run_log.txt`](run_log.txt). It finished after **10 rounds**: the Critic gave
10/10, wrote `DECISION: STOP` and called `exit_loop`, which ended the
`LoopAgent`. The Critic's scores went up steadily:

| Round | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Score | 5 | 5 | 6 | 7 | 7 | 7 | 7 | 8 | 9 | 10 → STOP |

Two earlier full runs during development ran all 30 rounds without the
Critic stopping. What was learned from them is described under Reflection.

## Architecture

```
LoopAgent "painter_critic_loop"          (max_iterations = 30)
 ├── LlmAgent "painter"   tools: draw_rectangle, draw_circle, draw_line,
 │                               draw_polygon, fill_gradient, clear_canvas
 └── LlmAgent "critic"    tools: exit_loop  (ADK built-in)
```

One iteration of the `LoopAgent` is one round: (1) the Painter draws or
refines, (2) the Critic reviews. Both agents use **Gemma4 26B MoE** on Lehmus
AI through ADK's `LiteLlm` wrapper (`openai/<model-id>`).

| File | Purpose |
|---|---|
| [`painter_critic/agent.py`](painter_critic/agent.py) | Model setup, the two `LlmAgent`s and the `LoopAgent` (`root_agent`) |
| [`painter_critic/tools.py`](painter_critic/tools.py) | The 6 drawing tools |
| [`painter_critic/canvas.py`](painter_critic/canvas.py) | The 200×200 Pillow canvas, one per session, protected by a lock, with a drawing history |
| [`painter_critic/callbacks.py`](painter_critic/callbacks.py) | Round counter, attaching the image, saving PNG and review files |
| [`painter_critic/prompts.py`](painter_critic/prompts.py) | Subject prompt and the two instruction providers |
| [`main.py`](main.py) | Creates the session and calls `runner.run_async` once |

## Design decisions

**ADK does the orchestration, not Python loops.** The rounds are a `LoopAgent`
with `max_iterations=30`. `main.py` calls `runner.run_async()` once; the
`async for` in it only prints the events ADK streams back. The Critic stops
the process with ADK's built-in `exit_loop` tool, which sets
`escalate=True`, and the `LoopAgent` ends on that. ADK 2.14.1 shows a
`DeprecationWarning` for `LoopAgent`; the assignment allows this because the
version is pinned.

**Both agents really see the canvas.** A `before_model_callback` on each agent
adds the current canvas as a `google.genai.types.Part` with `inline_data`
(PNG) to the request. LiteLLM turns it into an OpenAI `image_url` message, so
Gemma gets the actual pixels, not a description. For the Painter this runs
before *every* model call in its turn, so after each batch of tool calls it
sees the updated picture and doesn't have to guess where things are.

**The Painter knows what is already on the canvas.** Every successful tool
call adds a line to the canvas's drawing history, for example
`filled circle centre (100, 120) r=25 in #FFD700`. The Painter's instruction
includes this numbered history, so it can fix a specific shape at its exact
coordinates instead of guessing from the image. Together with the attached
image this gives the Painter both what the canvas looks like and how it was
drawn.

**Clearly separate roles.** The Painter's instruction says it is drawing, and
it gets the subject, the coordinate system, the round number and the Critic's
latest feedback. The Critic's instruction says it is evaluating what it sees,
and it gets the subject, its own feedback from the previous round (so it can
check whether that was followed) and a fixed output format:
`SCORE / WHAT WORKS / WHAT TO CHANGE / NEXT STEPS / DECISION`. The score
uses a fixed rubric: 1 point for each of the six required elements, plus up
to 4 points for overall quality. That keeps scores comparable from round to
round. Its next steps
have to name a tool, approximate coordinates and a hex colour, so they can be
acted on.

**Feedback goes through session state.** The Critic has
`output_key="critic_feedback"`. The Painter's instruction is a function of the
session state (an ADK `InstructionProvider`), so each round it reads the
newest feedback from state. Both agents use `include_contents="none"`. The
image already shows the full picture, so older chat history would only add
tokens; each agent gets its instruction, the current turn and the image.

**Clear stopping rule.** The Critic must choose STOP and call `exit_loop`
when its score is at least 7/10 and all six elements are present. The prompt
says that writing "STOP" without calling the tool does not end the run.
Otherwise the loop stops at 30 rounds. The Painter runs at temperature 0.2
and the Critic at 0.2, so edits and reviews stay consistent.

**Tools that draw many pixels.** There are six tools: rectangle, circle,
line, polygon, gradient and clear. Each one changes many pixels per call, so
there is visible progress every round. All arguments are checked (colours,
radius, line width, number of polygon points), and a bad call returns a
readable error the model can correct instead of crashing the run.

**Safe when tools run in parallel.** Gemma often asks for several tool calls
in one response, and ADK can run them at the same time. The canvas is a
Pillow image in a registry keyed by session id, and every change happens
inside a lock, so parallel tool calls can't overwrite each other's work.

**Lessons from short test runs, applied to the prompts.**
1. In an early run the Painter repainted the whole sky with `fill_gradient` in
   round 2 and erased the clouds it had drawn in round 1. The Painter's
   instruction now says to keep what already works and make targeted edits.
2. The Critic suggested "low opacity" clouds, which the tools can't do. The
   Critic's instruction now says the tools draw only solid, opaque colours.

**Saving the final review.** When the Critic stops, its response has both text
and the `exit_loop` call. ADK's `output_key` doesn't save text from responses
that contain a function call, so an `after_model_callback` writes every review
to `round_NN_critique.md`, including the last one.

**Keeping the API key secret.** The key is read from `.env` with
`python-dotenv`. `.env` is listed in `.gitignore`, and only `.env.example`
(with no key) is committed.

## Reflection

**What went well**
- The Critic really uses the image. Its reviews describe things only the
  picture shows: a sun bleeding into the lake, clouds that disappeared,
  a tree that "looks like a lollipop". The Painter fixed them in the next
  round.
- The ADK pieces fit the task well: a `LoopAgent` for rounds, `exit_loop` to
  stop, `output_key` and session state to pass feedback, callbacks to attach
  images and save files. No hand-written orchestration was needed.
- In the final run the painting improved steadily (5 → 10) and stopped by
  itself after 10 rounds, with an image saved for every round.

**What went wrong, and how it was fixed**
1. *The Critic never stopped (runs 1 and 2).* With the rule "STOP only if
   ≥ 8 and every element clearly recognisable, be demanding", the Critic gave
   8–8.5/10 several times and still wrote CONTINUE. Both runs went all 30
   rounds. Fix: a stop rule with no room for interpretation (≥ 7 and all six
   elements present means STOP, and STOP means calling `exit_loop`).
2. *Extra rounds made the picture worse.* Run 1 looked best around rounds
   20–24 and then fell apart: the reflection was erased and the sun ended up
   covering the mountains. Stopping on time matters as much as improving.
3. *The Painter kept starting over (run 2).* It only saw the image and the
   feedback, not how it had drawn things, so it guessed coordinates again and
   repainted whole areas (rounds 6, 12, 18, 26, 29). Scores jumped between 2
   and 7. Fix: the drawing history in the prompt, small focused edits after
   round 1, and a lower Painter temperature. Run 3 then improved steadily.
4. *Inconsistent scores.* Without a rubric the same picture could get very
   different scores. Fix: the six-element checklist.
5. *Remaining weakness:* the Critic can be generous at the end. It gave the
   final picture 10/10, although the tree's trunk is mostly hidden by its
   crown and the lake has visible rectangular colour bands. A vision model
   at 200×200 pixels misses small flaws. A stricter rubric (for example a
   separate check for the trunk) or a second Critic would help.
