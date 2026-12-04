"""Local retrieval-augmented generation (RAG) for the guide.

A small knowledge base of CAD documentation (curated passages plus imported FreeCAD wiki pages) is
searched with BM25 and, when an Ollama embedding model is available, with vectors; the two rankings
are fused. The guide puts the top passages in the model prompt and shows them as sources, so even a
small local model names the right buttons, workbenches and values. Everything runs on this machine.
"""
from .corpus import Passage, load_corpus
from .index import KnowledgeBase

__all__ = ["KnowledgeBase", "Passage", "load_corpus"]
