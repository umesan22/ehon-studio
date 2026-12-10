"""Loads heavy models one at a time and releases the previous one."""

import gc
import logging
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from ehon.config import Settings

logger = logging.getLogger(__name__)


def _empty_gpu_cache() -> None:
    """Empty the torch GPU cache when torch is already imported.

    A process that has not imported torch has no GPU cache to empty,
    so torch is never imported just to release a model.
    """
    torch = sys.modules.get("torch")
    if torch is None:
        return

    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    mps = getattr(torch.backends, "mps", None)
    if mps is not None and mps.is_available():
        torch.mps.empty_cache()


class ModelManager:
    """The only place that loads and releases models.

    Only one model is in use at a time. A ``use`` block in another thread waits
    until the current one ends. In the same thread, a nested ``use`` of the
    model already in use gets that model; a nested ``use`` of another model
    raises ``RuntimeError`` instead of releasing the model in use.
    A ``use`` of the same model from inside its own loader also raises
    ``RuntimeError`` instead of loading it twice.
    Unless ``keep_loaded`` is true, loading a model releases any other model
    held by the manager. When ``keep_loaded`` is not given, it comes from
    EHON_KEEP_MODELS_LOADED.
    """

    def __init__(self, keep_loaded: bool | None = None) -> None:
        if keep_loaded is None:
            keep_loaded = Settings().keep_models_loaded
        self.keep_loaded = keep_loaded
        # Reentrant so a nested use in the same thread fails or reuses
        # the model instead of waiting for itself forever.
        self._lock = threading.RLock()
        self._models: dict[str, Any] = {}
        self._active: str | None = None
        self._loading: str | None = None

    @property
    def loaded(self) -> list[str]:
        """Names of the models held now.

        Does not take the lock, so it never waits for a long use block.
        """
        return list(self._models.copy())

    @contextmanager
    def use[T](self, name: str, loader: Callable[[], T]) -> Iterator[T]:
        """Yield the model ``name``, loading it with ``loader`` when needed."""
        with self._lock:
            if self._active is not None and self._active != name:
                raise RuntimeError(
                    f"cannot use model {name!r} while model {self._active!r} is in use"
                )
            if self._loading == name:
                raise RuntimeError(f"cannot use model {name!r} while it is being loaded")
            outermost = self._active is None
            # Mark the model in use before loading, so a loader that calls
            # use() for another model fails instead of releasing this one.
            self._active = name
            try:
                if name not in self._models:
                    if not self.keep_loaded:
                        self._release_all()
                    self._loading = name
                    try:
                        self._models[name] = loader()
                    finally:
                        self._loading = None
                yield self._models[name]
            finally:
                if outermost:
                    self._active = None

    def release_all(self) -> None:
        """Release every model held by the manager."""
        with self._lock:
            if self._active is not None:
                raise RuntimeError(f"cannot release models while model {self._active!r} is in use")
            self._release_all()

    def _release_all(self) -> None:
        if not self._models:
            return
        for name in list(self._models):
            model = self._models.pop(name)
            close = getattr(model, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    # A failed close must not keep the other models or block the next load.
                    logger.exception("failed to close model %r", name)
            # Drop every local reference so gc can free the model.
            del close, model
        gc.collect()
        _empty_gpu_cache()
