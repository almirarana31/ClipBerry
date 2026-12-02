import threading
import time

from .domain import MANAGERS


class CapturePolicy:
    def __init__(self, settings):
        self.lock = threading.Lock()
        self.generation = 0
        self.settings = dict(settings)
        self.closed = False
        self.blocked = False

    def update(self, settings):
        with self.lock:
            self.generation += 1
            self.settings = dict(settings)

    def set_budget(self, within_budget):
        with self.lock:
            self.blocked = not within_budget

    def stop(self):
        with self.lock:
            self.closed = True
            self.generation += 1

    def active(self):
        s = self.settings
        return not (self.closed or self.blocked) and s["consent"] and not (
            s["paused"] or s["private"] or s["until"] > time.time()
        )

    def ticket(self, process):
        with self.lock:
            names = {p.strip().casefold() for p in self.settings["exclusions"].replace(",", "\n").splitlines()}
            if self.settings["managers"]:
                names |= MANAGERS
            if self.active() and (not process or process.casefold() not in names):
                return self.generation, dict(self.settings)

    def permits(self, generation):
        return self.generation == generation and self.active()

