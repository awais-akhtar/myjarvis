"""Polling helper shared by the tools and the live checks."""
import time


def wait_until(check, timeout: float = 25, message: str = "Timed out waiting for a condition",
               interval: float = 0.25, *, stop=None, backoff=False):
    """Poll ``check`` until it returns a truthy value, which is returned. Raises TimeoutError otherwise."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if stop:
            stop.check()
        value = check()
        if value:
            return value
        if stop:
            if stop.event.wait(interval):
                raise InterruptedError("Stopped")
        else:
            time.sleep(interval)
        if backoff:
            interval = min(.6, interval * 1.6)
    raise TimeoutError(message)
