"""The small always-on-top bar, the permission question, and the circle that points at things."""
from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk

BG, FG, DIM, ACCENT, RED = "#14161c", "#f4f5f7", "#9aa1ad", "#4f8cff", "#e5484d"
W, H = 420, 190


class Window:
    def __init__(self, on_text, on_stop):
        self.on_text, self.on_stop = on_text, on_stop
        self.calls: queue.Queue = queue.Queue()
        self.answer, self.answered = False, threading.Event()
        self.asking = False
        self.root = r = tk.Tk()
        r.title("Wingman")
        r.configure(bg=BG, padx=14, pady=10)
        r.attributes("-topmost", True)
        r.resizable(False, False)
        self.right = True
        self._place()
        self.state = tk.Label(r, text="Starting", bg=BG, fg=FG, font=("Segoe UI", 13, "bold"), anchor="w")
        self.state.pack(fill="x")
        self.words = tk.Label(r, bg=BG, fg=DIM, font=("Segoe UI", 10), anchor="nw", justify="left",
                              wraplength=W - 30, height=4)
        self.words.pack(fill="both", expand=True)
        self.normal = tk.Frame(r, bg=BG)
        self.entry = tk.Entry(self.normal, bg="#22252e", fg=FG, insertbackground=FG, relief="flat",
                              font=("Segoe UI", 11))
        self.entry.pack(side="left", fill="x", expand=True, ipady=5)
        self.entry.bind("<Return>", self._typed)
        self._button(self.normal, "Stop (F10)", RED, on_stop)
        self.normal.pack(fill="x")
        self.ask = tk.Frame(r, bg=BG)
        self._button(self.ask, "Don't allow", "#343946", lambda: self.reply(False))
        self._button(self.ask, "Allow", ACCENT, lambda: self.reply(True))
        r.protocol("WM_DELETE_WINDOW", r.destroy)
        r.update()
        self._hide_from_screenshots(r)
        r.after(30, self._pump)

    def _button(self, parent, text, color, command):
        tk.Button(parent, text=text, bg=color, fg="white", activebackground=color, activeforeground="white",
                  relief="flat", font=("Segoe UI", 10, "bold"), padx=10, command=command
                  ).pack(side="right", padx=(8, 0))

    def _place(self):
        x = self.root.winfo_screenwidth() - W - 24 if self.right else 24
        self.root.geometry(f"{W}x{H}+{x}+{self.root.winfo_screenheight() - H - 90}")

    @staticmethod
    def _hide_from_screenshots(win):
        """Keeps our own window out of what the AI sees (Windows 10 2004 and later)."""
        if sys.platform == "win32":
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
            ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11)

    # ---- everything below may be called from other threads; Tk itself only runs on the main one ----
    def _later(self, fn):
        self.calls.put(fn)

    def _pump(self):
        while not self.calls.empty():
            self.calls.get()()
        self.root.after(30, self._pump)

    def status(self, text):
        self._later(lambda: self.state.config(text=text))

    def log(self, text):
        print(text, flush=True)
        self._later(lambda: self.words.config(text=text[:230]))

    def confirm(self, question) -> bool:
        """Block the AI until the person answers. Silence for two minutes means no."""
        self.answered.clear()
        self.answer, self.asking = False, True

        def show():
            self.state.config(text="Can I do this?")
            self.words.config(text=question[:230], fg=FG)
            self.normal.pack_forget()
            self.ask.pack(fill="x")
            self.root.bell()
        self._later(show)
        self.answered.wait(120)
        self.asking = False

        def hide():
            self.ask.pack_forget()
            self.words.config(fg=DIM)
            self.normal.pack(fill="x")
        self._later(hide)
        return self.answer

    def reply(self, yes: bool):
        if self.asking:
            self.answer = yes
            self.answered.set()

    def avoid(self, x, y):
        """Step aside if the AI is about to click where this window is."""
        done = threading.Event()

        def move():
            r = self.root
            if (r.winfo_rootx() - 12 <= x <= r.winfo_rootx() + W + 12
                    and r.winfo_rooty() - 45 <= y <= r.winfo_rooty() + H + 12):
                self.right = not self.right
                self._place()
                r.update_idletasks()
            done.set()
        self._later(move)
        done.wait(1)

    def point(self, x, y, label):
        def show():
            size, key = 90, "#010203"
            t = tk.Toplevel(self.root, bg=key)
            t.overrideredirect(True)
            t.attributes("-topmost", True)
            if sys.platform == "win32":
                t.attributes("-transparentcolor", key)  # clicks pass through the clear part
            c = tk.Canvas(t, width=360, height=size + 44, bg=key, highlightthickness=0)
            c.create_oval(180 - size // 2 + 4, 4, 180 + size // 2 - 4, size - 4, outline=ACCENT, width=6)
            box = c.create_text(180, size + 20, text=label[:45], fill="white", font=("Segoe UI", 12, "bold"))
            c.tag_lower(c.create_rectangle([v + d for v, d in zip(c.bbox(box), (-10, -6, 10, 6))],
                                           fill=ACCENT, outline=""), box)
            c.pack()
            t.geometry(f"+{int(x) - 180}+{int(y) - size // 2}")
            t.after(6000, t.destroy)
        self._later(show)

    def _typed(self, _):
        text = self.entry.get().strip()
        self.entry.delete(0, "end")
        if text:
            self.on_text(text)

    def run(self):
        self.root.mainloop()
