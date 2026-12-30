# script-to-cartoon

A Claude skill that turns a script into a vertical cut-out cartoon video, with voice-over, camera moves and sound effects.

<img src="docs/demo.gif" width="270" alt="Demo: an orange toaster throws a slice of bread into the sky, then points after it">

You say: *"Make a 20-second cartoon about why bread goes stale."* Claude writes the script, asks for your OK, gets one
picture sheet and the voice lines, describes the video in a small JSON file, and renders the MP4 on your computer.

## Try it free (no account, no AI)

```bash
pip install opencv-python-headless numpy     # also needs ffmpeg
python3 skills/script-to-cartoon/scripts/demo.py demo
```

This draws an original toaster, animates it, and writes `demo/demo.mp4`.

## How it works

One sheet holds every pose, so the character stays the same and you pay for one picture instead of one per pose:

<img src="docs/sheet.png" width="480" alt="One picture sheet with three toaster poses and a slice of bread">

The renderer cuts it up and animates it on the words of the script:

<img src="docs/frames.png" width="760" alt="Four frames from the finished demo video">

Both pictures and the clip above come from the free demo, not from an AI service.

## Install

**Claude Code**

```
/plugin marketplace add ddas94/script-to-cartoon
/plugin install script-to-cartoon@script-to-cartoon
```

Or copy `skills/script-to-cartoon/` into `~/.claude/skills/`.

**Claude app:** zip the `skills/script-to-cartoon` folder and upload it as a skill in your settings.

This is a skill, not a connector: there is no server to run and nothing to sign in to. For AI pictures and voices, connect
[Higgsfield](https://higgsfield.ai) and [ElevenLabs](https://elevenlabs.io) separately, or use your own files.

## What you can make

| Ask for | You supply |
|---|---|
| A fact or explainer Short from a topic | Nothing; approve the script |
| A cartoon from your own script | The script |
| Your own drawing, animated | A sheet of poses, or separate transparent PNGs |
| A video with your own voice | One recording per line |
| A silent draft to test the timing | Nothing; lines can be plain durations |
| The same story with another voice or language | New voice clips; the animation re-times itself |
| Square or wide versions | A different `size`, with positions adjusted |

## Use the renderer without Claude

```bash
studio.py cut sheet.png art calm point shock    # sheet to separate sprites
studio.py check story.json check.png            # every key moment in one picture
studio.py render story.json out.mp4             # --scale 0.5 --fps 15 for a quick preview, --scale 2 for 4K
```

The `story.json` format is described in [SKILL.md](skills/script-to-cartoon/SKILL.md).

Measured on two CPU cores with no graphics card, for a simple 25-second story at 30 fps: preview 4 s, 1080x1920
25 s, 4K 105 s. Busier scenes take longer.

## Limits

- One flat, cut-out style. No lip-sync and no captions.
- AI picture sheets sometimes have touching drawings. The cutter stops and says so; generate again with more space.

## Licence and legal

[MIT](LICENSE): use it, change it, sell what you make with it. The services you connect have their own terms, summarised
in [THIRD_PARTY.md](THIRD_PARTY.md). This is an independent project, not affiliated with Anthropic, Higgsfield or ElevenLabs.

Thanks to [Danny Why](https://www.youtube.com/watch?v=QDEFSbl8BxY), whose tutorial on cut-out cartoon Shorts prompted this
project. The code and instructions here were written separately.

Tests: `python3 -m unittest discover tests`
