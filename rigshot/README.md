# Rigshot

Your own AI video studio. Describe a shot or add a picture, choose how the camera moves,
and get a short video clip. It runs on your own graphics card: no account, no API key and
no cost per clip.

## What you need

- A PC with an NVIDIA card (12 GB of video memory recommended)
- [Python 3.12](https://www.python.org/downloads/release/python-3120/)
- About 15 GB of free disk space

## Start it

- **Windows:** double-click `start.bat`
- **Linux:** `./start.sh`

Then open http://localhost:8002. The first start downloads several GB, and the first clip
after each start waits for the model to load.

To look around without a graphics card, run `start.bat demo` or `./start.sh demo`. Demo mode
uses no AI: it slides and zooms a flat picture to show what each camera move does, and keeps
its clips separate from real ones.

## Making a clip

1. **The shot.** Describe what is in it, or press **Start from a picture** to open on a
   photo of yours. You can do both.
2. **Camera move.** Fifteen moves: push in, pull back, crash zoom, orbit, crane up and down,
   slide left and right, whip pan, handheld, vertigo, fly-through, tilt up, low track and
   locked off. Hover a tile to see the move.
3. **Finish.** Pick a look, a shape (tall, wide or square), a length (2 to 5 seconds) and a speed.
4. Press **Roll camera**. Clips render one at a time and collect under **Takes**.

**Another take** runs the same settings again for a different result. **Reuse settings** puts
a take's settings back in the form so you can change one thing.

## Working through a scene

Open **Shot list** at the top of the form and paste a shot list: a list of shots, each with a
description, camera move, look, shape and length. Press a shot to fill in the form, then
**Roll camera**. Shots you have already made get a tick. The list stays in your browser
until you remove it.

## How fast it is

**Fast draft** renders a smaller picture in fewer passes; **Full quality** is sharper and
slower. Shorter clips finish sooner. Each take shows how long it took, so you can see what
your own card manages. Expect closer to a minute than to a couple of seconds for an AI clip.

## Files

```
app/moves.py   camera moves, looks, shapes and lengths (edit this to add your own)
app/render.py  video model, and the demo stand-in
app/studio.py  the queue that renders clips one at a time
app/server.py  local web server
app/web/       the page
data/          your clips (not committed)
tests/         python -m pytest
```

The AI path uses the same LTX-Video setup as Worldloop. It has been tested in demo mode only,
not yet on a graphics card.
