"""Per-worker notices and cancellation. Foreground callers keep normal console output."""
from concurrent.futures import CancelledError
from contextlib import contextmanager
from contextvars import ContextVar
from socket import SHUT_RDWR
from threading import Event

current_job = ContextVar("current_job", default=None)


class JobContext:
    def __init__(self):
        self.cancelled = Event()
        self.notices = []
        self.socket = None

    def cancel(self):
        self.cancelled.set()
        sock = self.socket
        if sock is not None:
            try:
                sock.shutdown(SHUT_RDWR)
            except OSError:
                pass


def checkpoint():
    job = current_job.get()
    if job is not None and job.cancelled.is_set():
        raise CancelledError()


def notice(*parts):
    job = current_job.get()
    if job is None:
        print(*parts)
    else:
        checkpoint()
        if len(job.notices) < 5:
            job.notices.append(" ".join(map(str, parts)))


@contextmanager
def interruptible(connection):
    job = current_job.get()
    try:
        if job is not None:
            checkpoint()
            connection.connect()
            job.socket = connection.sock
            checkpoint()
        yield
    finally:
        if job is not None:
            job.socket = None
        connection.close()
