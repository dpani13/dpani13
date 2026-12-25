"""Start Wingman: python -m wingman.main"""
from __future__ import annotations

import os
import queue
import re
import threading
import traceback
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"
TALK, STOP = "f9", "f10"
READY = "Hold F9 and talk"


def load_key():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return
    if not ENV.exists():
        print("Wingman thinks with Claude, which bills your Anthropic account for what you use.\n"
              "1. Go to https://platform.claude.com, add some credit and set a monthly spending limit\n"
              "2. Create an API key and paste it here. It is saved only on this computer.")
        key = input("API key: ").strip()
        if not key:
            raise SystemExit("No key, so Wingman can't start.")
        with os.fdopen(os.open(ENV, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
            f.write(f"ANTHROPIC_API_KEY={key}\n")
    os.environ["ANTHROPIC_API_KEY"] = ENV.read_text().partition("=")[2].strip()


def yes_or_no(text: str) -> bool | None:
    """Understand a spoken answer. Anything unclear is neither."""
    words = set(re.findall(r"[a-z']+", text.lower()))
    if words & {"no", "nope", "don't", "dont", "stop", "cancel", "not", "never", "wait"}:
        return False
    return True if words & {"yes", "yeah", "yep", "sure", "okay", "ok", "allow"} else None


class App:
    def __init__(self):
        from .agent import Agent
        from .computer import Computer
        from .voice import Ears, Mouth
        from .window import Window
        self.jobs: queue.Queue = queue.Queue()
        self.ui = Window(self.request, self.halt)
        self.ears, self.mouth = Ears(), Mouth()
        self.agent = Agent(Computer(self.ui.avoid), self.ui)
        self.talking = False

    def request(self, text):
        """New words always win: whatever is running stops and this comes next."""
        self.ui.log(f"You: {text}")
        if self.ui.asking:
            answer = yes_or_no(text)
            if answer is None:
                self.ui.log("Please say yes or no.")
            else:
                self.ui.reply(answer)
            return
        self.halt()
        if re.fullmatch(r"\W*(stop|cancel|never ?mind)( it| that)?\W*", text, re.I):
            return
        self.jobs.put(text)

    def halt(self):
        self.mouth.quiet()
        while not self.jobs.empty():
            self.jobs.get_nowait()
        self.agent.stop.set()
        self.ui.reply(False)

    def work(self):
        self.ui.status("Loading (the first time takes a few minutes)")
        try:
            self.ears.load()
            self.ui.status(READY)
        except Exception as e:
            self.ui.log(f"Voice isn't available ({e}). You can still type below.")
            self.ui.status("Type what you need")
        while True:
            text = self.jobs.get()
            try:
                answer = self.agent.handle(text)
            except Exception as e:
                traceback.print_exc()
                answer = f"Something went wrong: {type(e).__name__}."
            self.ui.log(f"{answer}\n\nAbout ${self.agent.cost:.2f} used since you started me.")
            self.ui.status(READY)
            self.mouth.say(answer)

    # ---- keys ----
    def pressed(self, key):
        name = getattr(key, "name", None)
        if name == STOP:
            self.halt()
        elif name == TALK and not self.talking:
            self.talking = True
            self.mouth.quiet()
            if not self.ui.asking:
                self.agent.stop.set()  # hands off the mouse while the person is talking
            try:
                self.ears.start()
                self.ui.status("Listening")
            except Exception as e:
                self.ui.log(f"No microphone: {e}")

    def released(self, key):
        if getattr(key, "name", None) == TALK and self.talking:
            self.talking = False
            threading.Thread(target=self.heard, daemon=True).start()

    def heard(self):
        try:
            text = self.ears.finish()
        except Exception as e:
            return self.ui.log(f"Couldn't hear that: {e}")
        if text:
            self.request(text)
        else:
            self.ui.status("Didn't catch that. " + READY)

    def run(self):
        from pynput import keyboard
        keyboard.Listener(on_press=self.pressed, on_release=self.released, daemon=True).start()
        threading.Thread(target=self.work, daemon=True).start()
        self.ui.run()


if __name__ == "__main__":
    load_key()
    from .computer import use_real_pixels
    use_real_pixels()
    App().run()
