"""In-memory nonce cache for replay-attack protection.

Tracks nonces (e.g. the AES nonces used by stembot/processor.py) that have been seen
within a rolling time window, so that a request replaying a previously used nonce can
be detected and rejected. Entries are evicted lazily: each call sweeps NONCE_MAP for
nonces older than NONCE_EXPIRATION_SECS and discards them before checking the incoming
nonce, so a nonce that reappears only after its prior entry has expired is treated as
new. Access to the shared NONCE_MAP is serialized with NONCE_LOCK so the cache is safe
to use from multiple request-handling threads.
"""
import time
import threading

NONCE_EXPIRATION_SECS = 300
NONCE_MAP = {}
NONCE_LOCK = threading.Lock()


def check_nonce(inp_nonce: bytes) -> bool:
    """Check whether a nonce has already been used within the expiration window.

    Sweeps NONCE_MAP, discarding any nonce last seen more than NONCE_EXPIRATION_SECS
    ago, and in the same pass checks whether inp_nonce matches any remaining
    (non-expired) entry. If a match is found, inp_nonce is a replay and is rejected.
    Otherwise, inp_nonce is recorded with the current time and accepted.

    Args:
        inp_nonce: The nonce to check, as raw bytes.

    Returns:
        True if inp_nonce has not been used within the expiration window (and has
        now been recorded as seen), False if it is a replay of a still-valid nonce.
    """
    with NONCE_LOCK:
        for nonce, create_time in list(NONCE_MAP.items()):
            if time.time() - create_time > NONCE_EXPIRATION_SECS:
                del NONCE_MAP[nonce]
            elif inp_nonce == nonce:
                return False
        NONCE_MAP[inp_nonce] = time.time()
        return True
