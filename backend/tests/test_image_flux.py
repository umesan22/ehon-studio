import sys
import types
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, get_args

import pytest

from ehon import __main__ as cli
from ehon.models import image_flux
from ehon.models.image_flux import (
    ALLOW_PATTERNS,
    IMAGE_MODEL_NAME,
    MODEL_ID,
    STEPS,
    TEXT_MODEL_NAME,
    DiffusersBackend,
    FluxImageEngine,
    build_prompt,
    load_art_styles,
    select_device,
)
from ehon.models.manager import ModelManager
from ehon.schemas import IMAGE_SIZES, ArtStyle, Aspect

STYLES = {"watercolor": "soft watercolor picture book", "crayon": "crayon drawing"}


@dataclass
class FakeImage:
    """Stands in for a PIL image: save writes a marker file."""

    label: str

    def save(self, out: Path) -> None:
        out.write_text(self.label, encoding="utf-8")


@dataclass
class FakeResult:
    images: list[FakeImage]


@dataclass
class FakeTextPipeline:
    events: list[str]
    encoded: list[tuple[str, str]] = field(default_factory=list)

    def encode_prompt(self, prompt: str, device: str) -> tuple[str, str]:
        self.events.append("encode")
        self.encoded.append((prompt, device))
        return (f"embeds:{prompt}", "text_ids")


@dataclass
class FakeImagePipeline:
    events: list[str]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def __call__(self, **kwargs: Any) -> FakeResult:
        self.events.append("draw")
        self.calls.append(kwargs)
        callback = kwargs["callback_on_step_end"]
        for step in range(kwargs["num_inference_steps"]):
            callback(self, step, 1000 - step, {})
        return FakeResult([FakeImage("drawn")])


@dataclass
class FakeBackend:
    """FluxBackend without torch: records loads and returns fake pipelines."""

    events: list[str] = field(default_factory=list)
    device: str = "mps"
    # Raised by open_image when set.
    open_error: Exception | None = None
    # Called before each load of the image pipeline when set.
    before_load_image: Callable[[], None] | None = None

    def __post_init__(self) -> None:
        self.text = FakeTextPipeline(self.events)
        self.image = FakeImagePipeline(self.events)

    def load_text_pipeline(self) -> FakeTextPipeline:
        self.events.append("load_text")
        return self.text

    def load_image_pipeline(self) -> FakeImagePipeline:
        if self.before_load_image is not None:
            self.before_load_image()
        self.events.append("load_image")
        return self.image

    def no_grad(self) -> AbstractContextManager[Any]:
        return nullcontext()

    def generator(self, seed: int) -> tuple[str, int]:
        return ("generator", seed)

    def open_image(self, path: Path) -> tuple[str, Path]:
        if self.open_error is not None:
            raise self.open_error
        return ("reference", path)


class RecordingManager(ModelManager):
    """ModelManager that records loads and releases into the backend's events."""

    def __init__(self, events: list[str], keep_loaded: bool) -> None:
        super().__init__(keep_loaded=keep_loaded)
        self.events = events

    def _release_all(self) -> None:
        if self._models:
            self.events.append("release:" + ",".join(sorted(self._models)))
        super()._release_all()


def make_engine(keep_loaded: bool = False) -> tuple[FluxImageEngine, FakeBackend, ModelManager]:
    backend = FakeBackend()
    manager = RecordingManager(backend.events, keep_loaded)
    return FluxImageEngine(manager=manager, backend=backend, styles=STYLES), backend, manager


def test_builds_prompt_from_style_and_reports_four_steps(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()
    steps: list[tuple[int, int]] = []
    out = tmp_path / "images" / "page_001.png"

    result = engine.generate(
        "a small fox in a forest",
        "watercolor",
        None,
        out,
        7,
        lambda done, total: steps.append((done, total)),
        "landscape",
    )

    assert result == out
    assert out.read_text(encoding="utf-8") == "drawn"
    assert backend.text.encoded == [
        ("soft watercolor picture book, a small fox in a forest", "mps")
    ]
    assert steps == [(1, 4), (2, 4), (3, 4), (4, 4)]
    (call,) = backend.image.calls
    assert (call["width"], call["height"]) == (1024, 768)
    assert call["num_inference_steps"] == STEPS == 4
    assert call["guidance_scale"] == 1.0
    assert call["generator"] == ("generator", 7)
    assert call["image"] is None


@pytest.mark.parametrize(
    ("aspect", "size"), [("landscape", (1024, 768)), ("portrait", (768, 1024))]
)
def test_draws_at_size_of_aspect(tmp_path: Path, aspect: Aspect, size: tuple[int, int]) -> None:
    engine, backend, _ = make_engine()

    engine.generate("a fox", "watercolor", None, tmp_path / "p.png", 0, None, aspect)

    (call,) = backend.image.calls
    assert (call["width"], call["height"]) == size == IMAGE_SIZES[aspect]


def test_passes_reference_image(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()
    reference = tmp_path / "reference.png"

    engine.generate(
        "a fox by a river", "crayon", reference, tmp_path / "p.png", 3, None, "landscape"
    )

    (call,) = backend.image.calls
    assert call["image"] == ("reference", reference)


def test_opens_reference_before_loading_any_model(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()

    backend.open_error = FileNotFoundError(tmp_path / "missing.png")

    with pytest.raises(FileNotFoundError):
        engine.generate(
            "a fox",
            "watercolor",
            tmp_path / "missing.png",
            tmp_path / "p.png",
            0,
            None,
            "landscape",
        )

    assert "load_text" not in backend.events
    assert backend.image.calls == []


def test_encodes_before_drawing_and_passes_embeddings(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()

    engine.generate("a fox", "watercolor", None, tmp_path / "p.png", 0, None, "landscape")

    assert backend.events == [
        "load_text",
        "encode",
        f"release:{TEXT_MODEL_NAME}",
        "load_image",
        "draw",
    ]
    (call,) = backend.image.calls
    assert "prompt" not in call
    assert call["prompt_embeds"] == "embeds:soft watercolor picture book, a fox"


@pytest.mark.parametrize("keep_loaded", [False, True])
def test_never_holds_text_encoder_and_transformer_together(
    tmp_path: Path, keep_loaded: bool
) -> None:
    engine, backend, manager = make_engine(keep_loaded)
    held: list[list[str]] = []
    backend.before_load_image = lambda: held.append(manager.loaded)

    engine.generate("a fox", "watercolor", None, tmp_path / "1.png", 0, None, "landscape")
    engine.generate("a fox", "watercolor", None, tmp_path / "2.png", 1, None, "landscape")

    assert held == [[], []]
    # The second picture releases the transformer before loading the text encoder.
    assert backend.events.count(f"release:{IMAGE_MODEL_NAME}") == 1
    assert backend.events.index(f"release:{IMAGE_MODEL_NAME}") < backend.events.index(
        "load_text", 1
    )


def test_same_input_and_seed_give_same_call(tmp_path: Path) -> None:
    engine, backend, _ = make_engine()
    reference = tmp_path / "reference.png"

    for name in ("a.png", "b.png"):
        engine.generate("a fox", "crayon", reference, tmp_path / name, 42, None, "landscape")

    first, second = (
        {key: value for key, value in call.items() if key != "callback_on_step_end"}
        for call in backend.image.calls
    )
    assert first == second


def test_unknown_style_fails() -> None:
    with pytest.raises(ValueError, match="oil"):
        build_prompt("oil", "a fox", STYLES)


def test_art_styles_file_has_every_style() -> None:
    styles = load_art_styles()

    assert set(styles) == set(get_args(ArtStyle))
    assert all(prompt.strip() for prompt in styles.values())
    assert build_prompt("anime", "a fox", styles) == f"{styles['anime']}, a fox"


def test_art_styles_can_be_changed_without_code(tmp_path: Path) -> None:
    path = tmp_path / "art_styles.json"
    path.write_text('{"watercolor": "pastel sketch"}', encoding="utf-8")

    assert build_prompt("watercolor", "a fox", load_art_styles(path)) == "pastel sketch, a fox"


def test_runs_without_torch_and_diffusers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # None in sys.modules makes an import fail, even after another test imported the module.
    for name in ("torch", "diffusers"):
        monkeypatch.setitem(sys.modules, name, None)
    engine, _, _ = make_engine()

    engine.generate("a fox", "watercolor", None, tmp_path / "p.png", 0, None, "landscape")


def test_image_command_with_fake_models(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv("EHON_FAKE_MODELS", "1")
    out = tmp_path / "fox.png"

    cli.main(["image", "a small fox in a forest", "--style", "watercolor", "--out", str(out)])

    assert out.read_bytes().startswith(b"\x89PNG")
    captured = capsys.readouterr()
    assert captured.out.strip() == str(out)
    assert "step 4/4" in captured.err


def fake_torch(cuda: bool, mps: bool) -> types.SimpleNamespace:
    """A torch module with only what DiffusersBackend and select_device use."""

    class Generator:
        def __init__(self, device: str) -> None:
            self.device = device
            self.seed: int | None = None

        def manual_seed(self, seed: int) -> "Generator":
            self.seed = seed
            return self

    return types.SimpleNamespace(
        cuda=types.SimpleNamespace(is_available=lambda: cuda),
        backends=types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: mps)),
        bfloat16="bfloat16",
        Generator=Generator,
    )


@pytest.mark.parametrize(
    ("cuda", "mps", "expected"),
    [(True, True, "cuda"), (False, True, "mps"), (False, False, "cpu")],
)
def test_select_device_prefers_cuda_then_mps(
    monkeypatch: pytest.MonkeyPatch, cuda: bool, mps: bool, expected: str
) -> None:
    monkeypatch.setitem(sys.modules, "torch", fake_torch(cuda, mps))

    assert select_device() == expected


def test_download_model_gets_only_diffusers_files(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, list[str]]] = []

    def snapshot_download(repo_id: str, allow_patterns: list[str]) -> str:
        calls.append((repo_id, allow_patterns))
        return "/models/flux"

    hub = types.SimpleNamespace(snapshot_download=snapshot_download)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)

    assert image_flux.download_model() == "/models/flux"
    assert MODEL_ID == "black-forest-labs/FLUX.2-klein-4B"
    assert calls == [(MODEL_ID, ALLOW_PATTERNS)]
    assert set(ALLOW_PATTERNS) == {
        "model_index.json",
        "scheduler/*",
        "text_encoder/*",
        "tokenizer/*",
        "transformer/*",
        "vae/*",
    }
    assert not any(pattern.endswith(".safetensors") for pattern in ALLOW_PATTERNS)


@dataclass
class FakeLoadedPipeline:
    kwargs: dict[str, Any]
    device: str | None = None

    def to(self, device: str) -> "FakeLoadedPipeline":
        self.device = device
        return self


def install_fake_diffusers(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    """Put fake torch and diffusers in sys.modules and record from_pretrained calls."""
    loads: list[tuple[str, dict[str, Any]]] = []

    class Flux2KleinPipeline:
        @staticmethod
        def from_pretrained(path: str, **kwargs: Any) -> FakeLoadedPipeline:
            loads.append((path, kwargs))
            return FakeLoadedPipeline(kwargs)

    monkeypatch.setitem(sys.modules, "torch", fake_torch(cuda=False, mps=True))
    monkeypatch.setitem(
        sys.modules, "diffusers", types.SimpleNamespace(Flux2KleinPipeline=Flux2KleinPipeline)
    )
    monkeypatch.setattr(image_flux, "download_model", lambda: "/models/flux")
    return loads


def test_load_text_pipeline_has_no_transformer_and_vae(monkeypatch: pytest.MonkeyPatch) -> None:
    loads = install_fake_diffusers(monkeypatch)

    pipe = DiffusersBackend().load_text_pipeline()

    assert loads == [
        ("/models/flux", {"transformer": None, "vae": None, "torch_dtype": "bfloat16"})
    ]
    assert pipe.device == "mps"


def test_load_image_pipeline_has_no_text_encoder(monkeypatch: pytest.MonkeyPatch) -> None:
    loads = install_fake_diffusers(monkeypatch)

    pipe = DiffusersBackend().load_image_pipeline()

    assert loads == [
        ("/models/flux", {"text_encoder": None, "tokenizer": None, "torch_dtype": "bfloat16"})
    ]
    assert pipe.device == "mps"


def test_generator_is_seeded_on_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", fake_torch(cuda=True, mps=False))

    generator = DiffusersBackend().generator(42)

    assert generator.device == "cpu"
    assert generator.seed == 42
