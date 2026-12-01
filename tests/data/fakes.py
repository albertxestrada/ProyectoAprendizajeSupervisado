"""Dobles de prueba para las descargas: una sesión HTTP sin red."""

import threading

import requests


class FakeResponse:
    def __init__(self, status_code: int, body: bytes):
        self.status_code = status_code
        self._body = body

    def iter_content(self, chunk_size=1):
        if isinstance(self._body, BaseException):
            # La conexión se corta a mitad: llega un trozo y luego el error.
            yield b"trozo"
            raise self._body
        for start in range(0, len(self._body), chunk_size):
            yield self._body[start:start + chunk_size]

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Error", response=self)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class FakeSession:
    """Devuelve, por URL, la siguiente respuesta de la lista y anota cada llamada."""

    def __init__(self, responses: dict[str, list[tuple[int, bytes]]]):
        self._responses = {url: list(items) for url, items in responses.items()}
        self._lock = threading.Lock()
        self.calls = []

    def get(self, url, params=None, stream=False, timeout=None):
        with self._lock:
            self.calls.append({"url": url, "params": params, "stream": stream, "timeout": timeout})
            status, body = self._responses[url].pop(0)
        return FakeResponse(status, body)
