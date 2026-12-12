"""Importato una volta sola dal processo che genera i worker (forkserver).

Importare Docling costa circa 10 s e 300 MB. Facendolo qui, ogni worker nasce per copia in
pochi centesimi di secondo e condivide quella memoria: riciclare o uccidere un worker non costa nulla.

Se il modulo di un convertitore ha una funzione warm_up(), la chiamiamo: è il posto per ciò che
altrimenti si carica al primo documento. Non deve lasciare thread accesi, perché dopo c'è una fork.
"""
import gc
import importlib
import os

for _module in filter(None, os.environ.get("SIIA43_PRELOAD", "").split(",")):
    try:
        getattr(importlib.import_module(_module), "warm_up", lambda: None)()
    except Exception:      # l'errore vero lo riporta il worker, quando prova a usare il convertitore
        pass
gc.collect()
gc.freeze()                # gli oggetti già creati non vengono più toccati: la memoria resta condivisa
