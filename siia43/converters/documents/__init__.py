"""Convertitori per documenti e presentazioni: Docling, Pandoc e MarkItDown dietro la stessa interfaccia.

Ogni adattatore importa il proprio tool in cima al modulo: così il processo che genera i
worker lo importa una volta sola (vedi pipeline/workers.py).
"""
