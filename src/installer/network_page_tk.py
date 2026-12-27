# -*- coding: utf-8 -*-
"""То же окно «Подключение к сети», что и network_page.py, на tkinter для Windows 7."""

import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk

from src.common.lang import tr
from src.common import tailscale_setup as ts

BG, CARD, BORDER, TEXT, MUTED = "#0D1117", "#161B22", "#30363D", "#E6EDF3", "#8B949E"


class NetworkFrame(tk.Frame):
    def __init__(self, root, mode, state, on_close, auto_install=False):
        super().__init__(root, bg=BG)
        self.mode, self.state, self.busy, self.reading = mode, state, "", False
        self.events = queue.Queue()
        tk.Label(self, text=tr("Осталось подключить этот ПК к сети"), bg=BG, fg="#FFFFFF",
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill=tk.X, pady=(0, 8))
        self.rows = {}
        for number, step in enumerate(ts.steps(state, mode), 1):
            card = tk.Frame(self, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
            card.pack(fill=tk.X, pady=(0, 8))
            mark = tk.Label(card, width=3, bg=CARD, font=("Segoe UI", 13, "bold"))
            mark.pack(side=tk.LEFT, padx=(6, 0))
            button = tk.Button(card, text=step["button"], width=12, fg=TEXT, relief=tk.FLAT,
                               font=("Segoe UI", 9, "bold"), command=lambda key=step["key"]: self.run(key))
            button.pack(side=tk.RIGHT, padx=10)
            col = tk.Frame(card, bg=CARD)
            col.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=7)
            tk.Label(col, text=step["title"], bg=CARD, fg=TEXT, font=("Segoe UI", 10, "bold"),
                     anchor="w").pack(fill=tk.X)
            text = tk.Label(col, bg=CARD, fg=MUTED, font=("Segoe UI", 9), anchor="w", justify=tk.LEFT, wraplength=390)
            text.pack(fill=tk.X)
            self.rows[step["key"]] = (number, mark, text, button)
        self.status = tk.Label(self, bg=BG, fg=TEXT, font=("Segoe UI", 9), anchor="w", justify=tk.LEFT, wraplength=560)
        self.status.pack(fill=tk.X)
        self.bar = ttk.Progressbar(self, maximum=100)
        self.bar.pack(fill=tk.X, pady=6)
        tk.Label(self, text=ts.next_hint(mode), bg=BG, fg=TEXT, font=("Segoe UI", 9), anchor="w", justify=tk.LEFT,
                 wraplength=560).pack(fill=tk.X)
        bottom = tk.Frame(self, bg=BG)
        bottom.pack(fill=tk.X, pady=(8, 0))
        style = dict(bg="#21262D", fg=TEXT, relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=12, pady=5)
        self.close_btn = tk.Button(bottom, command=on_close, **style)
        self.close_btn.pack(side=tk.RIGHT)
        self.manual = tk.Button(bottom, text=tr("Скачать вручную"), command=lambda: webbrowser.open(ts.DOWNLOAD_PAGE), **style)
        self._render()
        self.after(100, self._poll)
        self.after(3000, self._tick)
        if auto_install and not state["installed"]:
            self.after(0, lambda: self.run("install"))

    def _render(self):
        steps = ts.steps(self.state, self.mode)
        current = next((s["key"] for s in steps if not s["done"]), "")
        for s in steps:
            number, mark, text, button = self.rows[s["key"]]
            mark.configure(text="✓" if s["done"] else str(number), fg="#3FB950" if s["done"] else MUTED)
            text.configure(text=s["text"])
            if s["done"]:
                button.pack_forget()
            elif not button.winfo_manager():
                button.pack(side=tk.RIGHT, padx=10)
            button.configure(state=tk.NORMAL if s["ready"] and not self.busy else tk.DISABLED,
                             bg="#238636" if s["key"] == current and not self.busy else "#21262D")
        self.close_btn.configure(text=tr("Готово") if not current else tr("Настрою позже"))

    def _tick(self):
        self.refresh()
        self.after(3000, self._tick)

    def refresh(self):
        if not self.reading:
            self.reading = True
            threading.Thread(target=lambda: self.events.put(("state", ts.read_state())), daemon=True).start()

    def run(self, key):
        if self.busy:
            return
        self.busy = key
        self.status.configure(text="")
        self.manual.pack_forget()
        self._render()

        def work():
            error = ""
            try:
                ts.run_step(key, lambda value, text: self.events.put(("progress", (value, text))))
            except Exception as e:
                error = str(e) or type(e).__name__
            self.events.put(("finished", (key, error)))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        while not self.events.empty():
            kind, data = self.events.get()
            if kind == "state":
                if data["installed"] and not self.state["installed"] and not self.busy:
                    self.status.configure(text="")  # поставили вручную после неудачной загрузки
                    self.manual.pack_forget()
                self.reading, self.state = False, data
                self._render()
            elif kind == "progress":
                self.bar["value"] = data[0]
                self.status.configure(text=data[1])
            else:
                key, error = data
                self.busy = ""
                self.bar["value"] = 0
                self.status.configure(text=error)
                if error and key == "install":
                    self.manual.pack(side=tk.RIGHT, padx=8)
                self._render()
                self.refresh()
        self.after(100, self._poll)
