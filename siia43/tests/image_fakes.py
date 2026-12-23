"""Lettori finti per la fase immagini: rispondono dal colore di un pixel, senza GPU."""
import os
import signal
import time

from siia43.images.vlm import Reading

TEXT = "RELAZIONE ANNUALE 2026"


class Fake:
    """Bianca in alto a sinistra: testo. Blu: errore. Il resto: immagine con due parole."""
    name = "finto"
    pause = 0.0

    def read(self, images):
        time.sleep(self.pause)
        out = []
        for im in images:
            r, g, b = im.getpixel((0, 0))
            if (r, g, b) == (255, 255, 255):
                out.append(Reading("testo", f"# {TEXT}", ""))
            elif b > 200 and r < 50:
                out.append(ValueError("risposta senza JSON"))
            else:
                out.append(Reading("immagine", "Vendite; Q1", ""))
        return out

    def close(self):
        pass


class Slow(Fake):
    pause = 0.6


class Dying(Fake):
    """Muore al primo gruppo, come un motore che finisce la memoria."""

    def read(self, images):
        os.kill(os.getpid(), signal.SIGKILL)
