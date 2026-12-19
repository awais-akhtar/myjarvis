"""Polling helper shared by the tools and the live checks."""
import time


def wait_until(check, timeout: float = 25, message: str = "Timed out waiting for a condition", interval: float = 0.25):
    """Poll ``check`` until it returns a truthy value, which is returned. Raises TimeoutError otherwise."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(interval)
    raise TimeoutError(message)
