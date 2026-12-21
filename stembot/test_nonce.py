"""Unit tests for stembot.nonce.

Covers check_nonce's replay rejection, lazy expiration sweeping, and the
serialization provided by NONCE_LOCK.
"""
import threading
import unittest
from unittest.mock import patch

from stembot import nonce


class TestCheckNonce(unittest.TestCase):
    """Verify check_nonce's accept/reject decisions and NONCE_MAP bookkeeping."""

    def setUp(self):
        nonce.NONCE_MAP.clear()

    def tearDown(self):
        nonce.NONCE_MAP.clear()

    def test_first_use_of_nonce_is_accepted(self):
        """A nonce seen for the first time must be accepted."""
        self.assertTrue(nonce.check_nonce(b"n1"))

    def test_first_use_records_the_nonce(self):
        """Accepting a nonce must record it in NONCE_MAP."""
        nonce.check_nonce(b"n1")
        self.assertIn(b"n1", nonce.NONCE_MAP)

    def test_replayed_nonce_within_window_is_rejected(self):
        """Reusing a nonce before it expires must be rejected."""
        self.assertTrue(nonce.check_nonce(b"n1"))
        self.assertFalse(nonce.check_nonce(b"n1"))

    def test_distinct_nonces_are_each_accepted(self):
        """Two different nonces must each be accepted independently."""
        self.assertTrue(nonce.check_nonce(b"n1"))
        self.assertTrue(nonce.check_nonce(b"n2"))


class TestCheckNonceExpiration(unittest.TestCase):
    """Verify time-based expiration and sweeping, with time.time() mocked for determinism."""

    def setUp(self):
        nonce.NONCE_MAP.clear()

    def tearDown(self):
        nonce.NONCE_MAP.clear()

    @patch("stembot.nonce.time.time")
    def test_replay_exactly_at_expiration_boundary_is_still_rejected(self, mock_time):
        """At exactly NONCE_EXPIRATION_SECS elapsed, the entry must not yet be expired."""
        mock_time.return_value = 1000.0
        self.assertTrue(nonce.check_nonce(b"n1"))

        mock_time.return_value = 1000.0 + nonce.NONCE_EXPIRATION_SECS
        self.assertFalse(nonce.check_nonce(b"n1"))

    @patch("stembot.nonce.time.time")
    def test_nonce_is_accepted_again_once_past_the_expiration_window(self, mock_time):
        """Once the recorded entry is older than NONCE_EXPIRATION_SECS, the same nonce
        must be treated as new rather than as a replay."""
        mock_time.return_value = 1000.0
        self.assertTrue(nonce.check_nonce(b"n1"))

        mock_time.return_value = 1000.0 + nonce.NONCE_EXPIRATION_SECS + 0.001
        self.assertTrue(nonce.check_nonce(b"n1"))

    @patch("stembot.nonce.time.time")
    def test_expired_entries_are_purged_while_checking_a_different_nonce(self, mock_time):
        """An expired entry must be swept from NONCE_MAP even when the nonce being
        checked is unrelated to it."""
        mock_time.return_value = 1000.0
        nonce.check_nonce(b"n1")

        mock_time.return_value = 1000.0 + nonce.NONCE_EXPIRATION_SECS + 1.0
        nonce.check_nonce(b"n2")

        self.assertNotIn(b"n1", nonce.NONCE_MAP)
        self.assertIn(b"n2", nonce.NONCE_MAP)

    @patch("stembot.nonce.time.time")
    def test_rejected_replay_does_not_refresh_the_recorded_time(self, mock_time):
        """A rejected replay must not update the originally recorded timestamp."""
        mock_time.return_value = 1000.0
        nonce.check_nonce(b"n1")

        mock_time.return_value = 1100.0
        self.assertFalse(nonce.check_nonce(b"n1"))

        self.assertEqual(nonce.NONCE_MAP[b"n1"], 1000.0)


class TestCheckNonceConcurrency(unittest.TestCase):
    """Verify NONCE_LOCK serializes the check-and-record so a race can't double-accept."""

    def setUp(self):
        nonce.NONCE_MAP.clear()

    def tearDown(self):
        nonce.NONCE_MAP.clear()

    def test_concurrent_calls_with_the_same_nonce_accept_exactly_once(self):
        """Only one of several concurrent callers sharing a nonce may be accepted."""
        thread_count = 8
        results = []
        barrier = threading.Barrier(thread_count)

        def worker():
            barrier.wait()
            results.append(nonce.check_nonce(b"same-nonce"))

        threads = [threading.Thread(target=worker) for _ in range(thread_count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), thread_count - 1)


if __name__ == "__main__":
    unittest.main()
