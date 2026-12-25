# Sidekick

Tell your computer what to do, out loud or by typing, and watch it happen.

Sidekick is a small bar that sits on your screen. You say "open my downloads folder and sort it by
size" or "find the cheapest flight to Lisbon next Friday", and Claude looks at your screen and works
the mouse and keyboard for you: clicking, typing, scrolling and switching between apps. You can
talk to it while it works ("no, the other tab") and it adjusts.

It runs on Windows, macOS and Linux (X11). Your voice is turned into text on your own computer;
screenshots and your requests go to Claude.

## Setup

1. Install [Python 3.12](https://www.python.org/downloads/release/python-3120/) (3.10 to 3.13 work).
2. Get a Claude API key at [platform.claude.com](https://platform.claude.com) (Settings → API keys).
   This is separate from a claude.ai subscription and is billed by use.
3. Start it:
   - **Windows:** double-click `start.bat`
   - **macOS / Linux:** `./start.sh`

   The first run installs what it needs, creates a `.env` file and asks you to paste the key after
   `ANTHROPIC_API_KEY=`. Start it again and the bar appears.
4. Run `start.bat check` (or `./start.sh check`) once. It tests the screen, mouse, microphone and
   key, and tells you plainly which one isn't working.

On **macOS**, allow your terminal app under System Settings → Privacy & Security for Accessibility,
Screen Recording and Microphone, then restart it. On **Linux**, typing accents or long text also
needs `xclip` (`sudo apt install xclip`), and Wayland sessions are not supported.

If you already use Anthropic's `ant` command-line tool, `ant auth login` works instead of a key
([install guide](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)).

## Using it

- **Say** what you want, or **type** it in the bar and press Enter.
- While it works, keep talking to steer it. Say **"stop"**, press **F9**, or shove the mouse into
  the top-left corner of the screen to halt it immediately.
- **F8** switches the microphone on and off. With the mic on it hears everything said near it, so
  switch it off when other people are talking.
- Before it pays, sends, posts, deletes, installs or changes settings, it asks first. Answer with
  the Yes / No buttons, or say or type your answer.
- It will not type passwords or card numbers. It asks you to enter those yourself.

`start.bat novoice` runs it with typed requests only. From a terminal,
`python -m app.main --text "open the calculator"` runs a single request.

## Be careful with it

Sidekick controls your real computer with your real accounts signed in. Claude can misread a
screen or click the wrong thing, and a web page or email can contain text written to trick it into
doing something you didn't ask for. It is told to ignore such text and to ask before anything hard
to undo, but those are instructions to a model, not guarantees.

- Watch it while it works, and keep a hand near F9.
- Close anything you would not want touched (banking, password managers) before a session.
- Everything it hears and does is written to `data/sidekick.log` on your computer.
- Screenshots of your whole primary screen are sent to Anthropic while a request is running.

## Cost and speed

Each step sends a screenshot to Claude, so a request costs a few cents and a long one more. The
default is Claude Opus 5.6 at low effort, the fastest setting. Expect a second or two per step: it
groups several actions into each step to keep things moving, but it is slower than a person on
tasks that are a single click. Opus 5.6 needs 30-day data retention on your API account, which is
the default.

Settings go in `.env` (see `.env.example`): the model, how hard it thinks per step, whether it
reads replies aloud, and the speech model and language.

## Files

```
app/main.py     starts everything; routes what you say (stop, answer, nudge, new request)
app/agent.py    the loop with Claude, and the rules it is given
app/actions.py  carries out each action and maps screenshot positions to the screen
app/desktop.py  the real mouse, keyboard and screen capture
app/voice.py    microphone, speech to text, reading replies aloud
app/ui.py       the bar
tests/          python -m pytest
```
