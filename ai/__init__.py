"""Modular multi-AI engine for VY Speech AI.

The modules in this package are deliberately independent of the HTTP layer in
``app.main``.  Providers implement the same interface, the router owns policy,
and the storage helpers keep secrets in the backend database only.
"""

from .config import DEFAULT_MODELS, PROVIDER_LABELS, SUPPORTED_OPERATIONS

__all__ = ["DEFAULT_MODELS", "PROVIDER_LABELS", "SUPPORTED_OPERATIONS"]
