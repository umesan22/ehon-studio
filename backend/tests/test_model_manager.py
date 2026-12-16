import sys
import threading
import time
import types
import weakref
from collections.abc import Callable

import pytest

from ehon.models import manager as manager_module
from ehon.models.manager import ModelManager


@pytest.fixture(autouse=True)
def _clear_keep_models_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the tests independent of EHON_KEEP_MODELS_LOADED in the shell."""
    monkeypatch.delenv("EHON_KEEP_MODELS_LOADED", raising=False)


class DummyModel:
    def __init__(self, name: str) -> None:
        self.name = name
        self.closed = False

    def close(self) -> None:
        self.closed = True


class Loader:
    """Counts how many times each model is loaded and keeps the instances."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.models: dict[str, DummyModel] = {}

    def __call__(self, name: str) -> DummyModel:
        self.calls.append(name)
        model = DummyModel(name)
        self.models[name] = model
        return model


def test_using_b_releases_a() -> None:
    manager = ModelManager()
    loader = Loader()

    with manager.use("a", lambda: loader("a")) as a:
        assert a.name == "a"
    a_model = loader.models.pop("a")
    a_ref = weakref.ref(a_model)
    del a, a_model

    with manager.use("b", lambda: loader("b")) as b:
        assert b.name == "b"
        assert manager.loaded == ["b"]
        assert a_ref() is None

    assert loader.calls == ["a", "b"]


def test_release_calls_close() -> None:
    manager = ModelManager()
    loader = Loader()

    with manager.use("a", lambda: loader("a")):
        pass
    with manager.use("b", lambda: loader("b")):
        pass

    assert loader.models["a"].closed
    assert not loader.models["b"].closed


def test_model_without_close_is_released() -> None:
    manager = ModelManager()

    with manager.use("a", lambda: object()):
        pass
    with manager.use("b", lambda: object()):
        assert manager.loaded == ["b"]


def test_same_model_is_loaded_once() -> None:
    manager = ModelManager()
    loader = Loader()

    with manager.use("a", lambda: loader("a")) as first:
        pass
    with manager.use("a", lambda: loader("a")) as second:
        pass

    assert first is second
    assert loader.calls == ["a"]
    assert not first.closed


def test_keep_loaded_does_not_release() -> None:
    manager = ModelManager(keep_loaded=True)
    loader = Loader()

    with manager.use("a", lambda: loader("a")):
        pass
    with manager.use("b", lambda: loader("b")):
        pass
    with manager.use("a", lambda: loader("a")):
        pass

    assert manager.loaded == ["a", "b"]
    assert loader.calls == ["a", "b"]
    assert not loader.models["a"].closed


@pytest.mark.parametrize(("value", "expected"), [("1", True), ("true", True), ("0", False)])
def test_keep_loaded_reads_environment(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: bool
) -> None:
    monkeypatch.setenv("EHON_KEEP_MODELS_LOADED", value)

    assert ModelManager().keep_loaded is expected


def test_keep_loaded_environment_does_not_release(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EHON_KEEP_MODELS_LOADED", "true")
    manager = ModelManager()
    loader = Loader()

    with manager.use("a", lambda: loader("a")):
        pass
    with manager.use("b", lambda: loader("b")):
        pass

    assert manager.loaded == ["a", "b"]
    assert not loader.models["a"].closed


def test_keep_loaded_argument_overrides_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EHON_KEEP_MODELS_LOADED", "true")

    assert ModelManager(keep_loaded=False).keep_loaded is False


def test_release_all() -> None:
    manager = ModelManager(keep_loaded=True)
    loader = Loader()
    with manager.use("a", lambda: loader("a")):
        pass
    with manager.use("b", lambda: loader("b")):
        pass

    manager.release_all()

    assert manager.loaded == []
    assert loader.models["a"].closed
    assert loader.models["b"].closed


def test_only_one_use_at_a_time() -> None:
    manager = ModelManager()
    active = 0
    max_active = 0
    counter_lock = threading.Lock()

    def work(name: str) -> None:
        nonlocal active, max_active
        with manager.use(name, lambda: DummyModel(name)):
            with counter_lock:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.02)
            with counter_lock:
                active -= 1

    threads = [threading.Thread(target=work, args=(name,)) for name in "abab"]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert max_active == 1


def test_works_without_torch(monkeypatch: pytest.MonkeyPatch) -> None:
    # None in sys.modules makes an import fail, even after another test imported the module.
    monkeypatch.setitem(sys.modules, "torch", None)
    manager = ModelManager()
    loader = Loader()

    with manager.use("a", lambda: loader("a")):
        pass
    with manager.use("b", lambda: loader("b")):
        pass

    assert loader.models["a"].closed


def test_empties_gpu_cache_when_torch_is_imported(monkeypatch: pytest.MonkeyPatch) -> None:
    emptied: list[str] = []
    torch = types.SimpleNamespace(
        cuda=types.SimpleNamespace(
            is_available=lambda: True, empty_cache=lambda: emptied.append("cuda")
        ),
        backends=types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: True)),
        mps=types.SimpleNamespace(empty_cache=lambda: emptied.append("mps")),
    )
    monkeypatch.setitem(sys.modules, "torch", torch)

    manager_module._empty_gpu_cache()

    assert emptied == ["cuda", "mps"]


def run_with_timeout(func: Callable[[], None], seconds: float = 2.0) -> None:
    """Run func in a thread so a deadlock fails the test instead of hanging it."""
    errors: list[BaseException] = []

    def target() -> None:
        try:
            func()
        # Catch everything so the error is re-raised in the test thread.
        except BaseException as error:
            errors.append(error)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(seconds)
    assert not thread.is_alive(), "use() deadlocked"
    if errors:
        raise errors[0]


def test_nested_use_of_same_model_reuses_it() -> None:
    manager = ModelManager()
    loader = Loader()

    def nested() -> None:
        with manager.use("a", lambda: loader("a")) as outer:
            with manager.use("a", lambda: loader("a")) as inner:
                assert inner is outer
            assert not outer.closed
            assert manager.loaded == ["a"]
        # The outer block is over, so another model can be used.
        with manager.use("b", lambda: loader("b")):
            pass

    run_with_timeout(nested)
    assert loader.calls == ["a", "b"]
    assert loader.models["a"].closed


@pytest.mark.parametrize("keep_loaded", [False, True])
def test_nested_use_of_other_model_raises(keep_loaded: bool) -> None:
    manager = ModelManager(keep_loaded=keep_loaded)
    loader = Loader()

    def nested() -> None:
        with manager.use("a", lambda: loader("a")) as a:
            with pytest.raises(RuntimeError, match="'a' is in use"):
                with manager.use("b", lambda: loader("b")):
                    pass
            assert not a.closed
            assert manager.loaded == ["a"]
        with manager.use("b", lambda: loader("b")):
            pass

    run_with_timeout(nested)
    assert loader.calls == ["a", "b"]


def test_loader_using_other_model_raises() -> None:
    manager = ModelManager()
    loader = Loader()

    def load_a() -> DummyModel:
        with manager.use("b", lambda: loader("b")):
            pass
        return loader("a")

    def nested() -> None:
        with pytest.raises(RuntimeError):
            with manager.use("a", load_a):
                pass
        assert manager.loaded == []
        with manager.use("a", lambda: loader("a")):
            pass

    run_with_timeout(nested)
    assert loader.calls == ["a"]


def test_release_all_inside_use_raises() -> None:
    manager = ModelManager()
    loader = Loader()

    def nested() -> None:
        with manager.use("a", lambda: loader("a")):
            with pytest.raises(RuntimeError):
                manager.release_all()
            assert manager.loaded == ["a"]
        manager.release_all()

    run_with_timeout(nested)
    assert loader.models["a"].closed


def test_error_in_block_frees_manager() -> None:
    manager = ModelManager()
    loader = Loader()

    def nested() -> None:
        with pytest.raises(ValueError):
            with manager.use("a", lambda: loader("a")):
                raise ValueError("boom")
        with manager.use("b", lambda: loader("b")):
            pass

    run_with_timeout(nested)
    assert loader.models["a"].closed


def test_failed_loader_frees_manager() -> None:
    manager = ModelManager()

    def broken() -> DummyModel:
        raise OSError("missing file")

    def nested() -> None:
        with pytest.raises(OSError):
            with manager.use("a", broken):
                pass
        assert manager.loaded == []
        with manager.use("b", lambda: DummyModel("b")):
            pass

    run_with_timeout(nested)


def test_failed_close_still_releases(caplog: pytest.LogCaptureFixture) -> None:
    class BrokenClose(DummyModel):
        def close(self) -> None:
            raise RuntimeError("close failed")

    manager = ModelManager(keep_loaded=True)
    loader = Loader()
    with manager.use("broken", lambda: BrokenClose("broken")):
        pass
    with manager.use("a", lambda: loader("a")):
        pass

    manager.release_all()

    assert manager.loaded == []
    assert loader.models["a"].closed
    assert "failed to close model 'broken'" in caplog.text


def test_loader_using_same_model_raises() -> None:
    manager = ModelManager()
    loader = Loader()

    def nested() -> None:
        calls = 0

        def counting_load_a() -> DummyModel:
            nonlocal calls
            calls += 1
            with manager.use("a", counting_load_a):
                pass
            return loader("a")

        with pytest.raises(RuntimeError, match="being loaded"):
            with manager.use("a", counting_load_a):
                pass
        assert calls == 1
        assert loader.calls == []
        assert manager.loaded == []
        with manager.use("a", lambda: loader("a")) as a:
            assert a.name == "a"

    run_with_timeout(nested)
    assert loader.calls == ["a"]
