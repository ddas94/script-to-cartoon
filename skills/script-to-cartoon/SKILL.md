---
name: script-to-cartoon
description: Turns a script or a topic into a finished vertical cartoon video (MP4, up to 4K) with paper cut-out characters, voice-over, camera moves and sound effects. Use for cartoon Shorts, Reels or TikToks, animated explainers, or animating a flat character from pictures. Works with AI pictures and voices (Higgsfield, ElevenLabs) or with the user's own drawings and recordings.
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/studio.py *) Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/demo.py *)
---

# Script to cartoon

You write a script, get one picture sheet and one voice clip per line, and describe the video in `story.json`.
`scripts/studio.py` (next to this file) does the cutting, timing, animation and mixing. Do not write animation code.

Needs Python 3.10+, `pip install opencv-python-headless numpy`, and `ffmpeg` on the PATH. If anything is unclear, run
`scripts/demo.py OUT_DIR`: it is free, needs no account, and leaves a working `story.json` to copy from.

## 1. Script

Write 4 to 7 short spoken lines, 15 to 30 seconds in total (about 2.5 words a second). Line 1 is the question or claim
itself. The last line is the payoff. Check any factual claim against a reliable source and give the user the link.

For each line decide the one thing that visibly happens. Then list the drawings: character poses first, then objects
that move separately. Six to eight is usually plenty.

**Stop here and show the user** the script, the drawing list and the character idea, plus the expected cost if a paid
service will be used. Continue when they agree, or if they already said not to ask.

### The character must be original

Invent one, or use one the user owns. Give it a specific body, colour and one odd detail (a mustard teapot with a
chipped lid, a moss-green snail in rain boots). Never prompt with the name or look of an existing character, show,
channel, studio or living artist, and never use someone else's artwork as a reference picture. If the user asks for
that, say why it is a problem and offer an original design.

## 2. Pictures: one sheet, not one picture per pose

Asking for all poses in a single picture keeps the character consistent and costs one generation. Prompt:

> Character sheet, [N] separate full-body drawings of the same character in a grid of [C] columns and [R] rows, all at
> the same size, with wide empty space between them, nothing touching or overlapping. Character: [the original design].
> Row 1, left to right: [pose], [pose], [pose]. Row 2: [pose], [pose], [object alone]. Flat cartoon, bold dark
> outline of even width, solid colours. No text, labels, shadows, frames or scenery.

With the Higgsfield CLI (or use its connector, any other image tool, or the user's own drawings):

```bash
higgsfield generate cost   gpt_image_2_5 --prompt "$P" --aspect_ratio 3:2 --resolution 4k --quality high --background transparent
higgsfield generate create gpt_image_2_5 --prompt "$P" --aspect_ratio 3:2 --resolution 4k --quality high --background transparent --wait --json
```

Try the layout at `--resolution 1k --quality low` first. The user signs in with `higgsfield auth login`; never ask for a
password or key in chat. Download the `result_url`, then name the drawings in reading order:

```bash
python3 scripts/studio.py cut sheet.png art calm point shock bread
```

It removes a transparent or flat background and refuses to guess if the number of drawings does not match. Look at the
results once. If it warns about see-through areas, ask for "a plain flat light-blue background" in place of transparent.

## 3. Voice: one clip per line

Make a separate file for each line (`voice/1.mp3`, `voice/2.mp3`, ...). The clip lengths give the timing, so nothing has
to be transcribed. Use the user's recording, or a text-to-speech connector such as ElevenLabs with a relaxed,
conversational stock voice. Never clone or imitate a real person without their permission.

Animate before buying the voice if you like: `{"seconds": 2.5}` stands in for a clip.

## 4. story.json

Sizes are in pixels of a 1080x1920 frame, origin top left. Paths are relative to the file.

```json
{
  "background": ["#8FD3E8", "#E9F7F2"],
  "lines": [{"voice": "voice/1.mp3", "text": "So this is my toast."}, {"voice": "voice/2.mp3", "gap": 0.4}],
  "layers": [
    {"id": "hill", "rect": [-600, 1250, 2280, 1400], "color": "#A9D8A0", "depth": 3},
    {"id": "ground", "rect": [-600, 1500, 2280, 1200], "color": "#7DBE7A"},
    {"id": "hero", "height": 760, "at": [540, 1620], "poses": [[0, "art/calm.png"], ["L2", "art/shock.png"]]},
    {"id": "bread", "poses": "art/bread.png", "anchor": "center", "height": 260, "at": [540, 1060], "from": "L2",
     "move": [{"t": "L2", "y": 1060}, {"t": "L2+0.8", "x": 900, "y": 1500, "rot": 400, "arc": 500, "ease": "linear"}]}
  ],
  "camera": [{"t": "L2", "zoom": 1}, {"t": "L2+0.6", "zoom": 1.2, "y": 1100}],
  "shake": [{"t": "L2", "for": 0.5, "px": 14}],
  "puffs": [{"t": "L2", "for": 0.6, "at": [540, 880], "size": 70, "color": "#F4F1EA"}],
  "sounds": [{"t": "L2", "file": "sfx/pop.wav", "db": -16}]
}
```

- **Times** are seconds or script positions: `"L2"`, `"L2+0.4"`, `"L2.end-0.1"`, `"end"`. Prefer script positions, so the
  animation follows when a voice clip changes.
- **lines**: `voice` or `seconds`; `gap` is the pause after it (default 0.2). `tail` at the top level is the hold after
  the last line (default 0.5). `fps` defaults to 30, `size` to `[1080, 1920]`.
- **layers** are drawn far to near by `depth` (1 = main character, 3 = hills), then in file order. Distant layers move
  and zoom less. `at` is where the feet stand, or the middle with `"anchor": "center"`. `from` / `to` limit when it shows.
- **height** is the height of the first pose. Other poses keep the same scale; add a third value to a pose
  (`["L3", "art/x.png", 700]`) only if it came from a different sheet. `breathe: false` stops the idle movement.
- **move** and **camera** keys: the values named in a key glide to it, starting at the previous key (or at 0 s). To hold
  still and then move, first add a key where the move should begin, as `bread` does above. `ease`: smooth, linear, in, out, back (overshoots), cut.
  `arc` adds a throw of that height to the glide.
- **puffs** are outlined clouds for smoke, steam or dust.

What makes it feel alive: change pose on the word that causes it, one main action per line, a small object or camera
movement in every line, and a still moment before the biggest one. Keep the important part between y 250 and y 1500,
because app buttons cover the rest.

## 5. Check, preview, render

```bash
python3 scripts/studio.py check  story.json check.png
python3 scripts/studio.py render story.json preview.mp4 --scale 0.5 --fps 15
python3 scripts/studio.py render story.json final.mp4
```

Look at `check.png`: feet on the ground, nothing important cut off, every pose right for its line, first frame clear on
its own. Fix `story.json` and repeat; checking takes about a second. `--scale 2` gives 4K.

Send the user the video, the sources for the facts, and what was spent.

## 6. Before they publish

Tell the user what applies to them; details are in `THIRD_PARTY.md` in the project repository.

- Voices, pictures and sounds follow the terms of the service and **plan** they came from. Free voice plans often
  exclude commercial use.
- Only use sound effects and music whose licence allows it.
- Do not claim the pictures or voice were made by hand if they were generated.
