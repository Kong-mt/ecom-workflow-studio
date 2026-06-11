"""Stub for Week 2: vector-based scene retrieval.

Plan:
    1. Use sentence-transformers `clip-ViT-B-32` (or Voyage multimodal API) to embed:
       - all manifest items (offline, on seed)
       - the uploaded product image (online, on request)
    2. Store vectors in pgvector alongside manifest metadata.
    3. Retrieve top-k by cosine similarity, optionally re-rank by category filter.

Keep retriever.py's public surface (`pick_references` returning list[dict]) when wiring
this in — only the implementation should change.
"""
