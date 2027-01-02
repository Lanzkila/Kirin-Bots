"""Provider-isolated notification feed registry."""
from .registry import LABELS, PROVIDERS, fetch_source, resolve_source

__all__ = ["LABELS", "PROVIDERS", "fetch_source", "resolve_source"]
