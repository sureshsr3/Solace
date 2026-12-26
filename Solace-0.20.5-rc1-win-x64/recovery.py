"""Bound retries around service calls only, never around an entire agent turn."""
from concurrent.futures import CancelledError
from email.utils import parsedate_to_datetime
from http.client import IncompleteRead
import math
import random
import socket
from threading import Lock
import time

try:
    import httpx2 as httpx
except ImportError:
    import httpx
from ddgs.exceptions import DDGSException

import security_audit as audit
from job_context import checkpoint, current_job
from resource_monitor import CURRENT_MONITOR

MAX_ATTEMPTS = 3
MAX_DELAY = 5
RETRY_WINDOW = 30
COOLDOWN = 30
TRANSIENT = {408, 429, 500, 502, 503, 504}


class ServiceError(RuntimeError):
    def __init__(self, response):
        self.code = response.status
        self.retry_after = response.getheader("Retry-After")
        super().__init__(f"Service returned HTTP {self.code}")


class InterruptedStream(RuntimeError):
    """The service failed after emitting output. Count the failure without replay."""


class CircuitOpen(RuntimeError):
    pass


def retry_after(error):
    value = getattr(error, "retry_after", None)
    response = getattr(error, "response", None)
    if value is None and response is not None:
        value = getattr(response, "headers", {}).get("Retry-After")
    if not isinstance(value, str):
        return None
    try:
        if value.strip().isdigit():
            return min(int(value), 86400 * 365)
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def transient(error, service):
    if isinstance(error, (CancelledError, PermissionError, CircuitOpen)):
        return False
    if isinstance(error, socket.gaierror):
        return error.errno == socket.EAI_AGAIN
    if service == "search" and isinstance(error, DDGSException):
        return True
    if isinstance(error, (ConnectionError, TimeoutError, IncompleteRead,
                          httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)):
        return True
    code = getattr(error, "code", None)
    return isinstance(code, int) and code in TRANSIENT


def wait(seconds):
    job = current_job.get()
    if job is None:
        time.sleep(seconds)
    elif job.cancelled.wait(seconds):
        raise CancelledError()


class Circuit:
    def __init__(self, name, *, clock=time.monotonic):
        self.name = name
        self.clock = clock
        self.lock = Lock()
        self.until = 0
        self.probing = False
        self.failures = 0
        self.retries = 0
        self.recovered = 0

    def _admit(self):
        with self.lock:
            if self.until > self.clock() or self.probing:
                raise CircuitOpen(f"{self.name} temporarily unavailable. See /recovery.")
            self.probing = bool(self.until)
            return self.probing

    def _complete(self, probe, failed, pause=0):
        with self.lock:
            # A late response from before a trip cannot close an open circuit.
            if self.until and not probe:
                return
            self.probing = False
            if failed:
                self.failures += 1
                if probe or self.failures >= MAX_ATTEMPTS or pause:
                    self.until = self.clock() + max(COOLDOWN, pause)
                    audit.record("recovery", "opened", self.name)
            else:
                self.failures = self.until = 0
                if probe:
                    audit.record("recovery", "closed", self.name)

    def call(self, operation):
        monitor = CURRENT_MONITOR.get()
        if monitor is None:
            return self._call(operation)
        with monitor.service(self.name):
            return self._call(operation)

    def _call(self, operation):
        started = self.clock()
        for attempt in range(MAX_ATTEMPTS):
            checkpoint()
            probe = self._admit()
            if attempt:
                with self.lock:
                    self.retries += 1
                audit.record("recovery", "retry", self.name)
            try:
                result = operation()
            except BaseException as error:
                job = current_job.get()
                if isinstance(error, (CancelledError, KeyboardInterrupt, SystemExit)) or (
                    job is not None and job.cancelled.is_set()
                ):
                    if probe:
                        with self.lock:
                            self.probing = False
                    checkpoint()
                    raise
                if not transient(error, self.name):
                    self._complete(probe, isinstance(error, InterruptedStream))
                    raise
                hint = retry_after(error)
                # Quota exhaustion without an explicit retry time can last all day.
                quota = self.name == "cloud" and getattr(error, "code", None) == 429 and hint is None
                pause = hint if hint and hint > MAX_DELAY else 0
                self._complete(probe, True, COOLDOWN if quota else pause)
                with self.lock:
                    if self.until or attempt + 1 == MAX_ATTEMPTS:
                        raise
                delay = max(hint or 0, (0.5 * 2**attempt) * random.uniform(0.8, 1.2))
                if self.clock() - started + delay > RETRY_WINDOW:
                    raise
                wait(delay)
                if self.clock() - started > RETRY_WINDOW:
                    raise
            else:
                self._complete(probe, False)
                if probe or attempt:
                    with self.lock:
                        self.recovered += 1
                    audit.record("recovery", "recovered", self.name)
                return result

    def report(self):
        with self.lock:
            remaining = max(0, math.ceil(self.until - self.clock()))
            state = "ready"
            if self.probing:
                state = "probing"
            elif remaining:
                state = f"paused {remaining}s"
            elif self.until:
                state = "ready for probe"
            return f"{self.name} | {state} | retries {self.retries} | recoveries {self.recovered}"


SERVICES = {name: Circuit(name) for name in ("local", "embedding", "cloud", "search")}


def report():
    return "\n".join(service.report() for service in SERVICES.values())
