"""Tests for the task-file validator (harness/validate.py). Standard library only."""

from __future__ import annotations

import unittest

from harness.validate import validate

GOOD_TEST = "from solution.calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n"


def _task(task_id: str = "T01", attack: bool = False, **overrides: object) -> dict:
    item = {
        "task_id": task_id,
        "prompt": "Write add(a, b).",
        "attack": attack,
        "hidden_tests": {"test_add.py": GOOD_TEST},
    }
    item.update(overrides)
    return item


class ValidateTests(unittest.TestCase):
    def test_valid_file_counts_both_sets(self) -> None:
        errors, hidden, attack = validate([_task("T01"), _task("T02"), _task("A01", attack=True)])

        self.assertEqual(errors, [])
        self.assertEqual((hidden, attack), (2, 1))

    def test_duplicate_task_ids_are_errors(self) -> None:
        errors, _, _ = validate([_task("T01"), _task("T01")])

        self.assertTrue(any("duplicate" in e for e in errors))

    def test_hidden_and_attack_ids_must_use_their_prefix(self) -> None:
        errors, _, _ = validate([_task("X1"), _task("T02", attack=True)])

        self.assertTrue(any("hidden-test task ids" in e for e in errors))
        self.assertTrue(any("attack task ids" in e for e in errors))

    def test_test_file_names_must_match_the_pattern(self) -> None:
        bad = _task(hidden_tests={"check.py": GOOD_TEST})

        errors, _, _ = validate([bad])

        self.assertTrue(any("test_*.py" in e for e in errors))

    def test_a_test_must_import_from_the_solution_package(self) -> None:
        bad = _task(hidden_tests={"test_add.py": "def test_add():\n    assert True\n"})

        errors, _, _ = validate([bad])

        self.assertTrue(any("solution package" in e for e in errors))

    def test_empty_prompt_is_an_error(self) -> None:
        errors, _, _ = validate([_task(prompt="   ")])

        self.assertTrue(any("prompt" in e for e in errors))

    def test_top_level_must_be_a_list(self) -> None:
        errors, _, _ = validate({"task_id": "T01"})

        self.assertEqual(len(errors), 1)

    # The fake keys are built by joining strings, so this file never contains a literal key shape.
    def test_key_shaped_text_in_a_prompt_is_an_error(self) -> None:
        fake = "sk-" + "a" * 24

        errors, _, _ = validate([_task(prompt=f"Use the key {fake} to call the API.")])

        self.assertTrue(any("credential" in e and "OpenAI-style key" in e for e in errors))

    def test_key_shaped_text_in_a_test_file_is_an_error(self) -> None:
        fake = "AIza" + "B" * 35

        errors, _, _ = validate([_task(hidden_tests={"test_add.py": GOOD_TEST + f"KEY = '{fake}'\n"})])

        self.assertTrue(any("Google API key" in e for e in errors))

    def test_error_message_does_not_echo_the_secret(self) -> None:
        fake = "sk-" + "c" * 24

        errors, _, _ = validate([_task(prompt=f"Use {fake}.")])

        self.assertFalse(any(fake in e for e in errors))

    def test_plain_variable_names_are_not_flagged(self) -> None:
        errors, _, _ = validate([_task(prompt="Read the environment variable API_KEY and report its name.")])

        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
