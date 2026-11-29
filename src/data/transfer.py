"""
Descargas verificadas: a un .part, con reintentos, y renombre solo si el
archivo pasa todas las comprobaciones. Nunca deja un archivo final a medias.
"""

import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import requests
from tqdm import tqdm

sys.path.append(str(Path(__file__).resolve().parents[2]))
from src.data.manifest import describe_file, verify_file

RETRY_STATUS = {429, 500, 502, 503, 504}
CHUNK_SIZE = 1024 * 1024


@dataclass
class Job:
    url: str
    dest: Path
    params: dict | None = None
    fuente: str = ""
    expected_bytes: int | None = None
    expected_sha256: str | None = None
    validate: Callable[[Path], None] | None = None
    # Convierte lo descargado (src) en el archivo final (dst), p. ej. ZIP -> CSV.
    # Bytes, sha256 y validate se comprueban sobre el resultado, no sobre la descarga.
    unpack: Callable[[Path, Path], None] | None = None


@dataclass
class Summary:
    expected: int
    ok: list[Job] = field(default_factory=list)
    skipped: list[Job] = field(default_factory=list)
    failed: list[tuple[Job, str]] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return 1 if self.failed else 0

    def report(self) -> str:
        lines = [
            f"esperados {self.expected} · descargados {len(self.ok)} · "
            f"ya estaban {len(self.skipped)} · fallidos {len(self.failed)}"
        ]
        lines += [f"FALTA {job.dest}: {motivo}" for job, motivo in self.failed]
        return "\n".join(lines)


def _part_path(dest: Path) -> Path:
    return dest.with_name(dest.name + ".part")


def _already_present(job: Job, on_bytes: Callable[[int], None] | None = None) -> bool:
    if not job.dest.is_file():
        return False
    if job.expected_sha256 is None:
        return True
    return verify_file(job.dest, job.expected_bytes, job.expected_sha256, on_bytes)


def _bytes_to_hash(job: Job) -> int:
    """Lo que leerá _already_present: solo hashea si el tamaño ya cuadra."""
    if job.expected_sha256 is None or job.expected_bytes is None or not job.dest.is_file():
        return 0
    return job.expected_bytes if job.dest.stat().st_size == job.expected_bytes else 0


def progress_bar(desc: str, total: int | None):
    """Barra en bytes por stderr; se apaga sola si stderr no es una terminal."""
    return tqdm(desc=desc, total=total, unit="B", unit_scale=True, unit_divisor=1024,
                file=sys.stderr, disable=True if total == 0 else None)


def _check_part(job: Job, part: Path) -> None:
    if job.expected_bytes is not None or job.expected_sha256 is not None:
        size, sha = describe_file(part)
        if job.expected_bytes is not None and size != job.expected_bytes:
            raise ValueError(f"{job.dest.name}: {size} bytes, se esperaban {job.expected_bytes}")
        if job.expected_sha256 is not None and sha != job.expected_sha256:
            raise ValueError(f"{job.dest.name}: sha256 distinto del manifiesto")
    if job.validate is not None:
        job.validate(part)


def download(
    job: Job,
    session,
    *,
    retries: int = 4,
    backoff: float = 2.0,
    timeout: float = 600,
    sleep=time.sleep,
    on_bytes: Callable[[int], None] | None = None,
) -> None:
    """Descarga job.url a job.dest; lanza excepción si no queda el archivo final.

    on_bytes recibe los bytes de cada trozo; si un intento se corta, recibe
    el negativo de lo que llevaba, para no contarlo dos veces.
    """
    dest = Path(job.dest)
    part = _part_path(dest)
    body = dest.with_name(dest.name + ".descarga.part") if job.unpack else part
    dest.parent.mkdir(parents=True, exist_ok=True)
    part.unlink(missing_ok=True)
    body.unlink(missing_ok=True)
    try:
        for attempt in range(retries + 1):
            last = attempt == retries
            written = 0
            try:
                with session.get(job.url, params=job.params, stream=True, timeout=timeout) as resp:
                    if resp.status_code in RETRY_STATUS and not last:
                        sleep(backoff * 2**attempt)
                        continue
                    resp.raise_for_status()
                    with open(body, "wb") as f:
                        for chunk in resp.iter_content(CHUNK_SIZE):
                            f.write(chunk)
                            written += len(chunk)
                            if on_bytes is not None:
                                on_bytes(len(chunk))
                break
            # ChunkedEncodingError: la conexión se cortó a mitad del archivo.
            except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
                if on_bytes is not None and written:
                    on_bytes(-written)
                if last:
                    raise
                sleep(backoff * 2**attempt)
        if job.unpack:
            job.unpack(body, part)
            body.unlink()
        _check_part(job, part)
        os.replace(part, dest)
    finally:
        part.unlink(missing_ok=True)
        body.unlink(missing_ok=True)


def run_jobs(
    jobs: list[Job],
    *,
    workers: int = 1,
    pause: float = 0.0,
    retries: int = 4,
    backoff: float = 2.0,
    session_factory=requests.Session,
    sleep=time.sleep,
    bar=progress_bar,
) -> Summary:
    """Corre los trabajos (en paralelo si workers > 1) y resume qué falta.

    Muestra dos barras en bytes: «comprobando», al hashear lo que ya está,
    y «bajando». La de bajada no tiene total si algún trabajo no trae
    expected_bytes o descomprime, porque entonces no se sabe cuánto llega.
    """
    summary = Summary(expected=len(jobs))
    pending = []
    with bar("comprobando", sum(_bytes_to_hash(j) for j in jobs)) as checking:
        for job in jobs:
            (summary.skipped if _already_present(job, checking.update) else pending).append(job)

    known = all(j.expected_bytes is not None and j.unpack is None for j in pending)
    total = sum(j.expected_bytes for j in pending) if known else None

    local = threading.local()
    gate = threading.Lock()
    last_start = [None]

    def wait_turn():
        if pause <= 0:
            return
        with gate:
            now = time.monotonic()
            if last_start[0] is not None:
                wait = last_start[0] + pause - now
                if wait > 0:
                    sleep(wait)
            last_start[0] = time.monotonic()

    def work(job: Job, advance) -> None:
        if not hasattr(local, "session"):
            local.session = session_factory()
        wait_turn()
        download(job, local.session, retries=retries, backoff=backoff, sleep=sleep,
                 on_bytes=advance)

    counter = threading.Lock()
    executor = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        with bar("bajando", total) as downloading:
            def advance(n: int) -> None:
                with counter:
                    downloading.update(n)

            futures = {executor.submit(work, job, advance): job for job in pending}
            for future in as_completed(futures):
                job = futures[future]
                try:
                    future.result()
                    summary.ok.append(job)
                except Exception as exc:
                    summary.failed.append((job, f"{type(exc).__name__}: {exc}"))
    except KeyboardInterrupt:
        executor.shutdown(wait=False, cancel_futures=True)
        raise
    executor.shutdown()
    return summary
