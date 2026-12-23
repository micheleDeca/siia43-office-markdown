"""Fase immagini: le immagini salvate dalla conversione passano a un modello che le legge.

Gira nell'ambiente con le GPU (vLLM), separato da quello della pipeline: qui dentro si importa solo
la libreria standard, PIL e, quando serve, vLLM e RapidOCR. Uso:

    python -m siia43.images USCITA [--modello …] [--gpu 0,1]
"""
