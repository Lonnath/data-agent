"""Natural-language data analysis chat with a hexagonal architecture.

Layers (dependencies only point inwards):

- `dominio`     → pure rules: SQL validation, visualization, models. Imports nothing external.
- `puertos`     → interfaces (Protocol) the domain and application need from the outside world.
- `aplicacion`  → use cases that orchestrate the domain through the ports.
- `adaptadores` → concrete implementations: HTTP (FastAPI), PostgreSQL, Gemini, in-memory.
- `contenedor`  → the only place where adapters are wired to ports.
"""
