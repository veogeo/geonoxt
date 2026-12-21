"""Unit tests for the PostgreSQL sequence guard, using only the standard library."""
import unittest

from resource_sequence import SequenceDriftError, validate_sequence_state


class SequenceStateTests(unittest.TestCase):
    def state(self, **changes):
        return dict(last=4, called=True, maximum=4, increment=1, cache=1, cycle=False) | changes

    def test_used_and_unused_sequences(self):
        for changes in ({}, {"last": 5, "called": False}, {"maximum": None}, {"last": 8}):
            with self.subTest(changes=changes):
                validate_sequence_state(self.state(**changes))

    def test_explicit_ids_and_uncalled_sequence_are_detected(self):
        for changes in ({"maximum": 65}, {"called": False}, {"last": 1, "called": False, "maximum": 5}):
            with self.subTest(changes=changes), self.assertRaises(SequenceDriftError):
                validate_sequence_state(self.state(**changes))

    def test_unsupported_sequence_settings_fail_closed(self):
        for changes in ({"increment": 2}, {"cache": 5}, {"cycle": True}):
            with self.subTest(changes=changes), self.assertRaises(RuntimeError):
                validate_sequence_state(self.state(**changes))


if __name__ == "__main__":
    unittest.main()
