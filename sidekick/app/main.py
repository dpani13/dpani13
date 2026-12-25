"""Sidekick: tell your computer what to do, by voice or by typing, and watch it happen.

    python -m app.main            the bar, with voice
    python -m app.main --no-voice the bar, typed requests only
    python -m app.main --text "open the calculator"    one request from the terminal
    python -m app.main --check    test the screen, mouse, microphone and API key
"""
import argparse
import logging
import queue
import re
import sys
import threading

from .config import DATA, Settings, load_env

log = logging.getLogger("sidekick")

STOP_WORDS = {"stop", "stop it", "stop that", "cancel", "cancel that", "abort", "halt", "never mind",
              "nevermind", "stop stop"}
NO_KEY = "There is no Claude API key yet. Put one in the .env file, as the README's Setup section shows."


def is_stop(text: str) -> bool:
    return re.sub(r"[^\w\s]", "", text).strip().lower() in STOP_WORDS


class Controller:
    """Routes what the user says or types: stop, an answer to a question, a nudge mid-task, or a new request."""

    def __init__(self, agent, ui, speaker=None):
        self.agent, self.ui, self.speaker = agent, ui, speaker
        self.listener = None
        self.running = False
        self._requests: queue.Queue = queue.Queue()
        threading.Thread(target=self._work, daemon=True, name="worker").start()

    # -- input ------------------------------------------------------------------

    def submit(self, text: str) -> None:
        text = text.strip()
        if not text:
            return
        if is_stop(text):
            self.stop()
        elif self.ui.asking:
            self.ui.answer(text)
        elif self.running:
            self.agent.steer(text)
            self.ui.set_state("acting", f"Heard: {text}")
        else:
            self.running = True
            self._requests.put(text)
            self.ui.set_state("thinking", text)

    def stop(self) -> None:
        self.agent.stop.set()
        self.ui.cancel_question()
        if self.speaker:
            self.speaker.cancel()
        if not self.running:
            self.idle()

    def toggle_mic(self) -> None:
        if self.listener is None:
            return
        self.listener.enabled = not self.listener.enabled
        self.ui.set_mic("Mic on  F8" if self.listener.enabled else "Mic off  F8")
        if not self.running:
            self.idle()

    # -- output -----------------------------------------------------------------

    def idle(self, text: str = "") -> None:
        listening = self.listener is not None and self.listener.enabled
        hint = "Listening. Just say what you need." if listening else "Type what you need."
        self.ui.set_state("listening" if listening else "idle", text or hint)

    def status(self, state: str, text: str) -> None:  # called by the agent
        self.ui.set_state(state, text)

    def ask(self, question: str):  # called by the agent; blocks until answered
        if self.speaker:
            self.speaker.say(question)
        return self.ui.ask(question)

    def heard(self, state: str) -> None:  # called by the listener
        if state == "broken":
            self.listener = None
            self.ui.set_mic("No mic")
            self.idle("The speech model didn't load, so type instead. Details are in data/sidekick.log.")
        elif not self.running:
            if state == "hearing":
                self.ui.set_state("hearing", "Hearing you…")
            else:
                self.idle()

    def speaking(self, speaking: bool) -> None:  # don't let the mic hear our own voice
        if self.listener is not None:
            self.listener.muted = speaking

    def _work(self) -> None:
        while True:
            request = self._requests.get()
            while request:
                try:
                    reply = self.agent.run(request)
                except Exception as e:  # a bug must not kill the worker
                    log.exception("request failed")
                    reply = f"Something went wrong: {e}"
                # Anything said after Claude's last look at the screen becomes the next request.
                request = " ".join(self.agent.take_steers())
                if not request:
                    self.running = False
                self.idle(reply)
                if self.speaker and reply != "Stopped.":
                    self.speaker.say(reply)


class Console:
    """Stands in for the bar and controller when running one request from the terminal."""

    def status(self, state, text):
        print(f"[{state}] {text}", flush=True)

    def ask(self, question):
        try:
            return input(f"{question} ").strip() or "no"
        except (EOFError, KeyboardInterrupt):
            return None


def make_client():
    import anthropic

    return anthropic.Anthropic()


def make_agent(settings: Settings, ui_holder):
    from .actions import Executor
    from .agent import Agent
    from .desktop import PyAutoGuiDesktop

    executor = Executor(PyAutoGuiDesktop(), settings.max_edge, settings.max_image_tokens)
    return Agent(make_client(), executor, settings, ui_holder)


class _Late:
    """Lets the agent be built before the controller it reports to."""
    target = None

    def status(self, state, text):
        self.target.status(state, text)

    def ask(self, question):
        return self.target.ask(question)


def start_hotkeys(controller, executor) -> bool:
    """F9 stops, F8 switches the mic, from any app. Returns False if hotkeys aren't available."""
    try:
        from pynput import keyboard

        def on_press(key):
            if executor.injecting:  # our own key presses
                return
            if key == keyboard.Key.f9:
                controller.stop()
            elif key == keyboard.Key.f8:
                controller.toggle_mic()

        keyboard.Listener(on_press=on_press, daemon=True).start()
        return True
    except Exception:
        log.warning("global hotkeys unavailable", exc_info=True)
        return False


def check(settings: Settings) -> int:
    """Try each thing Sidekick depends on and say plainly what works."""
    ok = True

    def step(name, fn):
        nonlocal ok
        try:
            print(f"  ok    {name}: {fn()}")
        except Exception as e:
            ok = False
            print(f"  FAIL  {name}: {type(e).__name__}: {e}")

    from .actions import Executor
    from .desktop import PyAutoGuiDesktop

    desktop = None

    def screen():
        nonlocal desktop
        desktop = PyAutoGuiDesktop()
        executor = Executor(desktop, settings.max_edge, settings.max_image_tokens)
        shot = executor.screenshot()
        return f"screen {desktop.size()}, screenshots sent at {executor.shot_size} ({len(shot) // 1024} KB)"

    def mouse():
        x, y = desktop.position()
        desktop.move(x + 1 if x < 5 else x - 1, y)
        desktop.move(x, y)
        return "can move the pointer"

    def api():
        model = make_client().models.retrieve(settings.model)
        return f"key accepted, model {model.id}"

    def mic():
        import sounddevice as sd

        return sd.query_devices(kind="input")["name"]

    def speech():
        import faster_whisper  # noqa: F401

        return f"faster-whisper installed (the '{settings.whisper}' model downloads on first use)"

    step("Screen", screen)
    if desktop:
        step("Mouse", mouse)
    step("Claude API", api)
    step("Microphone", mic)
    step("Speech to text", speech)
    print("All good." if ok else "Fix the FAIL lines above (voice ones are optional: --no-voice).")
    return 0 if ok else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sidekick", description=__doc__.splitlines()[0])
    parser.add_argument("--text", help="run one request from the terminal and exit")
    parser.add_argument("--no-voice", action="store_true", help="typed requests only")
    parser.add_argument("--check", action="store_true", help="test screen, mouse, microphone and API key")
    args = parser.parse_args(argv)

    load_env()
    settings = Settings.from_env()
    DATA.mkdir(exist_ok=True)
    logging.basicConfig(filename=DATA / "sidekick.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")

    if args.check:
        return check(settings)

    late = _Late()
    try:
        agent = make_agent(settings, late)
    except Exception as e:
        print(f"Sidekick can't start: {type(e).__name__}: {e}")
        return 1

    if args.text:
        late.target = Console()
        print(agent.run(args.text))
        return 0

    from .ui import Bar

    holder = {}
    bar = Bar(on_submit=lambda text: holder["c"].submit(text), on_stop=lambda: holder["c"].stop(),
              on_mic=lambda: holder["c"].toggle_mic(), on_quit=lambda: holder["c"].stop())
    speaker = None
    if settings.speak:
        from .voice import Speaker

        speaker = Speaker(on_speaking=lambda on: holder["c"].speaking(on))
    controller = holder["c"] = late.target = Controller(agent, bar, speaker)

    if not args.no_voice:
        try:
            from .voice import Listener, Transcriber

            listener = Listener(Transcriber(settings.whisper, settings.language),
                                on_text=controller.submit, on_state=controller.heard)
            listener.start()
            controller.listener = listener
            bar.set_mic("Mic on  F8")
            bar.set_state("idle", "Loading the speech model (first time takes a minute)…")
        except Exception as e:
            log.warning("voice unavailable", exc_info=True)
            bar.set_mic("No mic")
            controller.idle(f"No microphone ({type(e).__name__}), so type instead.")
    else:
        bar.set_mic("No mic")
        controller.idle()
    start_hotkeys(controller, agent.executor)

    def verify():  # a wrong key should be obvious now, not at the first request
        try:
            agent.client.models.retrieve(settings.model)
        except Exception as e:
            log.warning("credential check failed", exc_info=True)
            problem = NO_KEY if isinstance(e, TypeError) else f"Claude isn't reachable with this key ({type(e).__name__})."
            bar.set_state("error", problem)

    threading.Thread(target=verify, daemon=True).start()
    bar.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
