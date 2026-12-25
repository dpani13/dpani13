# Wingman

Talk to your computer and it does the work: it sees your screen, moves the mouse, types, opens pages,
and points at things when you ask where they are. An original app inspired by voice computer-control agents.

## Start it (Windows)

1. Install [Python 3.12](https://www.python.org/downloads/release/python-3120/) and tick **Add python.exe to PATH**.
2. At [platform.claude.com](https://platform.claude.com), add credit, **set a monthly spending limit**, and create an API key.
   This is separate from a Claude subscription.
3. Double-click `start.bat` and paste the key. The first start downloads the speech model.

## Use it

- **Hold F9** and talk, then let go. Or type in the box.
- **F10** stops everything at once. Talking again also interrupts it.
- When it asks "Can I do this?", click a button, or hold F9 and say yes or no.

Try: "Open YouTube and search for lo-fi", "Where do I change my wallpaper?", "Rename this file to notes".

## Stay safe

- It really controls your computer, and AI makes mistakes. Watch it, and start with small things.
- It is told to ask before sending, buying, deleting, installing or changing settings. The app itself also
  blocks dangerous commands and card numbers until you allow them, but no check catches everything.
- Pictures of your main screen go to Anthropic while it works on a request. Close anything private first.
  Your voice is turned into text on your own computer.
- A web page can contain text that tries to trick the AI. Don't leave it alone on sites you don't trust.

## Limits

One screen (the main one), English speech, and a pause while it thinks between steps. It can't control windows running
as administrator. Made for Windows. To change the AI model or limits, edit the top of `wingman/agent.py`.
Tests: `python -m pytest`
