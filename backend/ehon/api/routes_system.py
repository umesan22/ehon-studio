"""The computer the server runs on, and the models: which are downloaded, and downloading them.

huggingface_hub is in the optional ``models`` group, so it is imported only
inside the functions that use it.
"""

import ctypes
import functools
import importlib.util
import os
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Protocol

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ehon.api import AppState, get_state
from ehon.models import image_flux, story_local, tts_kokoro
from ehon.pipeline.progress import EventFn, ProgressEvent

router = APIRouter()

State = Annotated[AppState, Depends(get_state)]
ModelName = Literal["story", "image", "tts"]
Device = Literal["cuda", "mps", "cpu"]
DOWNLOAD_LABEL = "モデルをダウンロードしています"
_GIB = 1024**3


@dataclass(frozen=True)
class ModelSpec:
    """A model and the files of its Hugging Face repository that the app uses."""

    name: ModelName
    repo_id: str
    # Every file of the repository when None.
    allow_patterns: tuple[str, ...] | None


# UniDic, which the speech engine also needs, is not on Hugging Face and is not downloaded here.
MODELS: tuple[ModelSpec, ...] = (
    ModelSpec("story", story_local.MODEL_ID, None),
    ModelSpec("image", image_flux.MODEL_ID, tuple(image_flux.ALLOW_PATTERNS)),
    ModelSpec(
        "tts",
        tts_kokoro.MODEL_ID,
        (tts_kokoro.CONFIG_FILE, tts_kokoro.MODEL_FILE, tts_kokoro.VOICE_FILE),
    ),
)
_MODELS_BY_NAME: dict[ModelName, ModelSpec] = {spec.name: spec for spec in MODELS}


class ModelState(BaseModel):
    name: ModelName
    downloaded: bool


class SystemInfo(BaseModel):
    device: Device
    memory_gb: float
    fake_models: bool
    models: list[ModelState]


class DownloadRequest(BaseModel):
    name: ModelName


class JobResponse(BaseModel):
    job_id: str


@functools.cache
def detect_device() -> Device:
    """cuda, mps or cpu, the first one that can be used. cpu when torch is not installed."""
    if importlib.util.find_spec("torch") is None:
        return "cpu"
    device = image_flux.select_device()
    return "cuda" if device == "cuda" else "mps" if device == "mps" else "cpu"


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def total_memory_bytes() -> int:
    """The physical memory of the computer."""
    if sys.platform == "win32":
        status = _MemoryStatus()
        status.dwLength = ctypes.sizeof(_MemoryStatus)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))  # type: ignore[attr-defined]
        return int(status.ullTotalPhys)
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


class HubApi(Protocol):
    """The two functions of huggingface_hub used here. Tests replace them."""

    def snapshot_download(self, repo_id: str, **kwargs: Any) -> Any: ...

    def hf_hub_download(self, repo_id: str, filename: str, **kwargs: Any) -> Any: ...


def _hub() -> HubApi:
    import huggingface_hub

    return huggingface_hub


def _patterns(spec: ModelSpec) -> list[str] | None:
    return list(spec.allow_patterns) if spec.allow_patterns is not None else None


def is_downloaded(spec: ModelSpec, hub: HubApi | None = None) -> bool:
    """True when every file of the model is in the Hugging Face cache. Never downloads."""
    if hub is None:
        if importlib.util.find_spec("huggingface_hub") is None:
            return False
        hub = _hub()
    try:
        hub.snapshot_download(spec.repo_id, allow_patterns=_patterns(spec), local_files_only=True)
    except Exception:
        # LocalEntryNotFoundError and the error for a partly downloaded snapshot.
        return False
    return True


def _byte_counter(on_bytes: Callable[[int], None]) -> type:
    """A stand-in for tqdm that hf_hub_download reports one file's bytes to.

    A download may make more than one bar (the bytes received and the bytes
    written); the file's progress is the largest count among them.
    """
    bars: list[Any] = []

    class _Bar:
        def __init__(self, *args: object, **kwargs: Any) -> None:
            # Plain numbers: huggingface_hub reads and sets ``total`` and compares it.
            self.n = int(kwargs.get("initial") or 0)
            self.total = kwargs.get("total") or 0
            bars.append(self)
            self._report()

        def _report(self) -> None:
            on_bytes(max(bar.n for bar in bars))

        def update(self, n: float | None = 1) -> None:
            # Negative after a failed resume: update(-resume_size).
            self.n += int(n or 0)
            self._report()

        def __enter__(self) -> "_Bar":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

        # Display methods do nothing. update_transfer is left out on purpose:
        # huggingface_hub would then treat this as its aggregating bar and make only one.
        def close(self) -> None:
            return None

        def refresh(self, *args: object, **kwargs: object) -> None:
            return None

        def reset(self, *args: object, **kwargs: object) -> None:
            return None

        def set_description(self, *args: object, **kwargs: object) -> None:
            return None

        def set_description_str(self, *args: object, **kwargs: object) -> None:
            return None

        def set_postfix(self, *args: object, **kwargs: object) -> None:
            return None

        def set_postfix_str(self, *args: object, **kwargs: object) -> None:
            return None

    return _Bar


def download_model(
    spec: ModelSpec, on_progress: Callable[[int, int], None], hub: HubApi | None = None
) -> None:
    """Download the files of ``spec`` that are not cached yet, one at a time.

    ``on_progress`` gets (bytes received, bytes of all files); files already in
    the cache count as received. An interrupted file continues where it stopped.
    """
    hub = hub if hub is not None else _hub()
    patterns = _patterns(spec)
    files: Sequence[Any] = hub.snapshot_download(
        spec.repo_id, allow_patterns=patterns, dry_run=True
    )
    total = sum(f.file_size or 0 for f in files)
    received = sum(f.file_size or 0 for f in files if not f.will_download)
    on_progress(received, total)
    for info in files:
        if not info.will_download:
            continue
        size = info.file_size or 0
        start = received

        def on_bytes(n: int, start: int = start, size: int = size) -> None:
            on_progress(start + min(max(n, 0), size), total)

        hub.hf_hub_download(
            spec.repo_id,
            info.filename,
            revision=info.commit_hash,
            tqdm_class=_byte_counter(on_bytes),
        )
        received += size
        on_progress(received, total)
    # Every file is cached, so this downloads nothing. It records the snapshot's
    # file list, which is_downloaded checks against without the network.
    hub.snapshot_download(spec.repo_id, allow_patterns=patterns)


def download_events(emit: EventFn) -> Callable[[int, int], None]:
    """Turn (received, total) bytes into "download" events, each percent once.

    The percent stays below 100 until the job's done event.
    """
    lock = threading.Lock()
    last = -1

    def on_progress(received: int, total: int) -> None:
        nonlocal last
        percent = min(99, received * 100 // total) if total > 0 else 0
        with lock:
            if percent <= last:
                return
            last = percent
        emit(
            ProgressEvent(
                stage="download",
                label=DOWNLOAD_LABEL,
                stage_percent=percent,
                overall_percent=percent,
            )
        )

    return on_progress


@router.get("/system")
def system_info(state: State) -> SystemInfo:
    fake = state.settings.fake_models
    return SystemInfo(
        device=detect_device(),
        memory_gb=round(total_memory_bytes() / _GIB, 1),
        fake_models=fake,
        # The dummy models have no files to download.
        models=[ModelState(name=s.name, downloaded=fake or is_downloaded(s)) for s in MODELS],
    )


@router.post("/models/download", status_code=202)
def start_download(body: DownloadRequest, state: State) -> JobResponse:
    spec = _MODELS_BY_NAME[body.name]
    fake = state.settings.fake_models

    def job(emit: EventFn) -> None:
        if fake:
            return
        download_model(spec, download_events(emit))

    return JobResponse(job_id=state.jobs.submit(job))
