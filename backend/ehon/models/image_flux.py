"""Image engine that runs FLUX.2 klein 4B with diffusers inside the app's Python.

The text encoder and the transformer are never in memory together
(docs/decisions/0003-image-runtime.md): the prompt is encoded by a pipeline that
holds only the text encoder, that pipeline is released, and then a pipeline that
holds only the transformer and the VAE draws from the prompt embeddings.

torch and diffusers are in the optional ``models`` group, so they are imported
only inside the functions that load and run the model.
"""

import json
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol

from ehon.models.base import ProgressFn
from ehon.models.manager import ModelManager
from ehon.schemas import IMAGE_SIZES, ArtStyle, Aspect

MODEL_ID = "black-forest-labs/FLUX.2-klein-4B"
# Only the files diffusers needs. The single-file checkpoint is not downloaded.
ALLOW_PATTERNS = [
    "model_index.json",
    "scheduler/*",
    "text_encoder/*",
    "tokenizer/*",
    "transformer/*",
    "vae/*",
]
TEXT_MODEL_NAME = "image_text_encoder"
IMAGE_MODEL_NAME = "image"
STEPS = 4
GUIDANCE_SCALE = 1.0
PROMPT_SEPARATOR = ", "
ART_STYLES_PATH = Path(__file__).with_name("art_styles.json")


def load_art_styles(path: Path = ART_STYLES_PATH) -> dict[str, str]:
    """The English style prompt of each art style, read from ``path``."""
    styles = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(styles, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in styles.items()
    ):
        raise ValueError(f"{path} must be a JSON object of style name to prompt")
    return styles


def build_prompt(style: ArtStyle, prompt: str, styles: dict[str, str]) -> str:
    """The style prompt of ``style``, then ``prompt``."""
    if style not in styles:
        raise ValueError(f"unknown art style {style!r}; add it to art_styles.json")
    return f"{styles[style]}{PROMPT_SEPARATOR}{prompt}"


class FluxBackend(Protocol):
    """The parts that need torch or diffusers. Tests replace them."""

    @property
    def device(self) -> str: ...

    def load_text_pipeline(self) -> Any:
        """A pipeline with only the text encoder and the tokenizer, on ``device``."""
        ...

    def load_image_pipeline(self) -> Any:
        """A pipeline with only the transformer, the VAE and the scheduler, on ``device``."""
        ...

    def no_grad(self) -> AbstractContextManager[Any]: ...

    def generator(self, seed: int) -> Any: ...

    def open_image(self, path: Path) -> Any: ...


def select_device() -> str:
    """cuda, mps or cpu, the first one that can be used."""
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def download_model() -> str:
    """Download ALLOW_PATTERNS of MODEL_ID (once) and return the local folder."""
    from huggingface_hub import snapshot_download

    return str(snapshot_download(MODEL_ID, allow_patterns=ALLOW_PATTERNS))


class DiffusersBackend:
    """FluxBackend with diffusers' Flux2KleinPipeline in bfloat16."""

    def __init__(self) -> None:
        self._device: str | None = None

    @property
    def device(self) -> str:
        if self._device is None:
            self._device = select_device()
        return self._device

    def load_text_pipeline(self) -> Any:
        import torch
        from diffusers import Flux2KleinPipeline

        pipe = Flux2KleinPipeline.from_pretrained(
            download_model(), transformer=None, vae=None, torch_dtype=torch.bfloat16
        )
        return pipe.to(self.device)

    def load_image_pipeline(self) -> Any:
        import torch
        from diffusers import Flux2KleinPipeline

        pipe = Flux2KleinPipeline.from_pretrained(
            download_model(), text_encoder=None, tokenizer=None, torch_dtype=torch.bfloat16
        )
        return pipe.to(self.device)

    def no_grad(self) -> AbstractContextManager[Any]:
        import torch

        return torch.no_grad()

    def generator(self, seed: int) -> Any:
        import torch

        # A CPU generator gives the same picture on every device.
        return torch.Generator(device="cpu").manual_seed(seed)

    def open_image(self, path: Path) -> Any:
        from diffusers.utils import load_image

        # An RGB image with the EXIF rotation applied.
        return load_image(str(path))


class FluxImageEngine:
    """ImageEngine that runs FLUX.2 klein 4B locally.

    Pass ``backend`` to replace the pipelines, for example in tests.
    """

    def __init__(
        self,
        manager: ModelManager | None = None,
        backend: FluxBackend | None = None,
        styles: dict[str, str] | None = None,
    ) -> None:
        self._manager = manager if manager is not None else ModelManager()
        self._backend: FluxBackend = backend if backend is not None else DiffusersBackend()
        self._styles = styles if styles is not None else load_art_styles()

    def encode(self, prompt: str) -> Any:
        """Prompt embeddings of ``prompt``. The text encoder is released before returning.

        ``release_all`` is called before loading the text encoder and after
        encoding, so the text encoder never shares memory with the transformer.
        It releases every model held by the same ModelManager, including the
        story and speech models, so even when ``keep_loaded`` is true, all
        models are released each time one picture is drawn.
        """
        self._manager.release_all()
        with self._manager.use(TEXT_MODEL_NAME, self._backend.load_text_pipeline) as pipe:
            with self._backend.no_grad():
                prompt_embeds = pipe.encode_prompt(prompt=prompt, device=self._backend.device)[0]
            # Drop this frame's reference so release_all can free the pipeline.
            del pipe
        # Frees memory with gc and the cuda or mps cache.
        self._manager.release_all()
        return prompt_embeds

    def generate(
        self,
        prompt: str,
        style: ArtStyle,
        reference: Path | None,
        out: Path,
        seed: int,
        on_step: ProgressFn | None,
        aspect: Aspect,
    ) -> Path:
        """Draw ``style`` + ``prompt`` at IMAGE_SIZES[aspect] in four steps and save it to ``out``.

        ``reference`` is the picture of the main character to keep the same look.
        """
        full_prompt = build_prompt(style, prompt, self._styles)
        # Open the reference first, so a wrong path fails before loading any model.
        image = self._backend.open_image(reference) if reference is not None else None
        prompt_embeds = self.encode(full_prompt)
        width, height = IMAGE_SIZES[aspect]

        def on_step_end(
            _pipe: Any, step: int, _timestep: Any, callback_kwargs: dict[str, Any]
        ) -> dict[str, Any]:
            if on_step is not None:
                on_step(step + 1, STEPS)
            return callback_kwargs

        with self._manager.use(IMAGE_MODEL_NAME, self._backend.load_image_pipeline) as pipe:
            result = pipe(
                image=image,
                prompt_embeds=prompt_embeds,
                width=width,
                height=height,
                num_inference_steps=STEPS,
                guidance_scale=GUIDANCE_SCALE,
                generator=self._backend.generator(seed),
                callback_on_step_end=on_step_end,
            )
            del pipe
        out.parent.mkdir(parents=True, exist_ok=True)
        result.images[0].save(out)
        return out
