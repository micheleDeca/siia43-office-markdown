"""Convertitore finto lento, per provare l'arresto e la ripresa della riga di comando con worker veri."""
import time

from siia43.contracts import Result


class Slow:
    name = "slow"

    def convert(self, path):
        time.sleep(0.3)
        return Result(f"# {path.name}\n\nconvertito\n", "slow 1.0")
