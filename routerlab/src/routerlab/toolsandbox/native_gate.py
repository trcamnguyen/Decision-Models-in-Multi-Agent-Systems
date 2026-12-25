"""Optional cross-process admission control for native-system API calls."""

from __future__ import annotations

from contextlib import contextmanager
import errno
import os
from pathlib import Path
import time


if os.name == "nt":
    import msvcrt

    def _lock(file) -> None:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)

    def _unlock(file) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock(file) -> None:
        fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(file) -> None:
        fcntl.flock(file.fileno(), fcntl.LOCK_UN)


@contextmanager
def model_slot():
    directory = os.environ.get("ROUTERLAB_NATIVE_REQUEST_GATE")
    if not directory:
        yield 0.0
        return
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    count = max(1, int(os.environ.get("ROUTERLAB_NATIVE_MAX_IN_FLIGHT", "1")))
    started = time.monotonic()
    while True:
        for slot in range(count):
            with (path / f"request-{slot}.lock").open("a+b") as file:
                file.seek(0)
                try:
                    _lock(file)
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK) and getattr(exc, "winerror", None) != 33:
                        raise
                    continue
                try:
                    yield time.monotonic() - started
                finally:
                    _unlock(file)
                return
        time.sleep(0.35)


def in_flight_credit_error(exc: Exception) -> bool:
    attempts = getattr(exc, "attempts", ())
    message = " ".join(str(item.get("provider_message", "")) for item in attempts) + " " + str(exc)
    return "in-flight requests" in message.casefold()
