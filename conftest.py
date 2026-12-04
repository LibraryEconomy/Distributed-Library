"""Root conftest.

Presence of this file is what makes pytest treat this directory as the rootdir,
so `import items.models` and `import distributed_library.settings` resolve from
the repo root (see `pythonpath = ["."]` in pyproject.toml).

Nothing else belongs here. Per-app fixtures go in each app's `tests/conftest.py`.
"""
