"""The small always-on-top bar: status, a box to type in, mic and stop buttons, yes/no questions."""
import queue
import sys
import threading
import tkinter as tk

BG, PANEL, TEXT, DIM = "#14161b", "#22262e", "#f3f4f6", "#9ca3af"
COLORS = {
    "idle": "#6b7280", "listening": "#34d399", "hearing": "#fbbf24", "thinking": "#60a5fa",
    "acting": "#a78bfa", "asking": "#f472b6", "error": "#f87171",
}
WIDTH = 640
HINT = "Type a request and press Enter"


class Bar:
    def __init__(self, on_submit, on_stop, on_mic, on_quit):
        self.on_submit, self.on_stop, self.on_mic, self.on_quit = on_submit, on_stop, on_mic, on_quit
        self._calls: queue.Queue = queue.Queue()
        self._answer: str | None = None
        self._answered = threading.Event()
        self.asking = False

        root = self.root = tk.Tk()
        root.title("Sidekick")
        root.configure(bg=BG)
        root.attributes("-topmost", True)
        if sys.platform == "win32":
            root.overrideredirect(True)  # no title bar; elsewhere that would block typing into the box
        try:
            root.attributes("-alpha", 0.96)
        except tk.TclError:
            pass
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self._quit)

        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=12, pady=(9, 4))
        self.dot = tk.Canvas(top, width=14, height=14, bg=BG, highlightthickness=0)
        self.dot_id = self.dot.create_oval(2, 2, 13, 13, fill=COLORS["idle"], outline="")
        self.dot.pack(side="left")
        tk.Label(top, text="Sidekick", bg=BG, fg=DIM, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(6, 8))
        self.close_btn = self._button(top, "✕", self._quit, width=2)
        self.close_btn.pack(side="right")
        self.stop_btn = self._button(top, "Stop  F9", self.on_stop)
        self.stop_btn.pack(side="right", padx=(0, 6))
        self.mic_btn = self._button(top, "Mic off", self.on_mic)
        self.mic_btn.pack(side="right", padx=(0, 6))
        self.status = tk.Label(root, text="Starting…", bg=BG, fg=TEXT, anchor="w", justify="left",
                               wraplength=WIDTH - 28, font=("Segoe UI", 10))
        self.status.pack(fill="x", padx=12)

        self.entry = tk.Entry(root, bg=PANEL, fg=DIM, insertbackground=TEXT, relief="flat",
                              highlightthickness=0, font=("Segoe UI", 11))
        self.entry.pack(fill="x", padx=12, pady=(6, 10), ipady=5)
        self.entry.insert(0, HINT)
        self.entry.bind("<FocusIn>", self._focus_in)
        self.entry.bind("<FocusOut>", self._focus_out)
        self.entry.bind("<Return>", self._submit)

        self.ask_row = tk.Frame(root, bg=BG)
        self._button(self.ask_row, "  Yes  ", lambda: self.answer("yes"), bg="#166534").pack(side="left")
        self._button(self.ask_row, "  No  ", lambda: self.answer("no"), bg="#7f1d1d").pack(side="left", padx=8)
        tk.Label(self.ask_row, text="or say / type your answer", bg=BG, fg=DIM,
                 font=("Segoe UI", 9)).pack(side="left")

        self._fit()
        for widget in (top, self.status, self.dot):  # drag the bar by its top rows
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag)
        root.after(40, self._drain)
        root.after(300, self._hide_from_capture)

    # -- window -----------------------------------------------------------------

    def _button(self, parent, text, command, width=None, bg=PANEL):
        return tk.Button(parent, text=text, command=command, bg=bg, fg=TEXT, activebackground="#374151",
                         activeforeground=TEXT, relief="flat", bd=0, highlightthickness=0, padx=8, pady=2, width=width,
                         font=("Segoe UI", 9), cursor="hand2", takefocus=0)

    def _fit(self) -> None:
        """Size the bar to its contents, keeping it just above the bottom of the screen."""
        self.root.update_idletasks()
        height = self.root.winfo_reqheight()
        if getattr(self, "_moved", False):
            self.root.geometry(f"{WIDTH}x{height}")
        else:
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            self.root.geometry(f"{WIDTH}x{height}+{(sw - WIDTH) // 2}+{sh - height - 90}")

    def _drag_start(self, event) -> None:
        self._grab = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag(self, event) -> None:
        self._moved = True
        self.root.geometry(f"+{event.x_root - self._grab[0]}+{event.y_root - self._grab[1]}")

    def _hide_from_capture(self) -> None:
        """On Windows, keep the bar out of the screenshots Claude sees (it stays visible to you)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetAncestor(self.root.winfo_id(), 2) or self.root.winfo_id()
            user32.SetWindowDisplayAffinity(hwnd, 0x11)  # WDA_EXCLUDEFROMCAPTURE
        except Exception:
            pass

    def _focus_in(self, _event) -> None:
        if self.entry.get() == HINT:
            self.entry.delete(0, "end")
            self.entry.configure(fg=TEXT)

    def _focus_out(self, _event) -> None:
        if not self.entry.get():
            self.entry.insert(0, HINT)
            self.entry.configure(fg=DIM)

    def _submit(self, _event) -> None:
        text = self.entry.get().strip()
        if text and text != HINT:
            self.entry.delete(0, "end")
            self.on_submit(text)

    def _quit(self) -> None:
        self.cancel_question()
        self.on_quit()
        self.root.destroy()

    def _drain(self) -> None:
        while True:
            try:
                self._calls.get_nowait()()
            except queue.Empty:
                break
        self.root.after(40, self._drain)

    def run(self) -> None:
        self.root.mainloop()

    # -- safe to call from any thread -------------------------------------------

    def set_state(self, state: str, text: str) -> None:
        def apply():
            self.dot.itemconfigure(self.dot_id, fill=COLORS.get(state, COLORS["idle"]))
            self.status.configure(text=text if len(text) <= 280 else text[:279] + "…")
            self._fit()
        self._calls.put(apply)

    def set_mic(self, label: str) -> None:
        self._calls.put(lambda: self.mic_btn.configure(text=label))

    def ask(self, question: str) -> str | None:
        """Show a question and wait for the answer. Returns None if it was cancelled."""
        self._answer = None
        self._answered.clear()
        self.asking = True

        def show():
            self.ask_row.pack(fill="x", padx=12, pady=(0, 10))
            self._fit()
        self._calls.put(show)
        self.set_state("asking", question)
        self._answered.wait()
        self.asking = False

        def hide():
            self.ask_row.pack_forget()
            self._fit()
        self._calls.put(hide)
        return self._answer

    def answer(self, text: str) -> bool:
        """Answer the question on screen. Returns False if nothing was being asked."""
        if not self.asking:
            return False
        self._answer = text
        self._answered.set()
        return True

    def cancel_question(self) -> None:
        if self.asking:
            self._answer = None
            self._answered.set()
