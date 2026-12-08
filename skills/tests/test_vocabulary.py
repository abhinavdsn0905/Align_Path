from django.test import SimpleTestCase

from skills.normalization import resolve_skill
from skills.vocabulary import VocabularyValidationError, load_vocabulary


class VocabularyTests(SimpleTestCase):
    def test_bundled_vocabulary_loads_and_resolves_aliases(self):
        vocabulary = load_vocabulary()

        python = resolve_skill("Py", vocabulary)
        postgresql = resolve_skill("Postgre SQL", vocabulary)
        csharp = resolve_skill("C #", vocabulary)

        self.assertEqual(python.skill_id, "python")
        self.assertEqual(postgresql.skill_id, "postgresql")
        self.assertEqual(csharp.skill_id, "csharp")

    def test_duplicate_ids_are_rejected(self):
        definitions = [
            {"id": "python", "canonical_name": "Python", "aliases": []},
            {"id": "python", "canonical_name": "Python 3", "aliases": []},
        ]

        with self.assertRaisesRegex(VocabularyValidationError, "Duplicate skill ID"):
            load_vocabulary(definitions)

    def test_aliases_cannot_map_to_multiple_skills(self):
        definitions = [
            {"id": "javascript", "canonical_name": "JavaScript", "aliases": ["JS"]},
            {"id": "javascript-short", "canonical_name": "JS", "aliases": []},
        ]

        with self.assertRaisesRegex(VocabularyValidationError, "maps to both"):
            load_vocabulary(definitions)

    def test_repeated_aliases_after_normalization_are_rejected(self):
        definitions = [
            {
                "id": "nodejs",
                "canonical_name": "Node.js",
                "aliases": ["Node JS", "node   js"],
            }
        ]

        with self.assertRaisesRegex(VocabularyValidationError, "repeats alias"):
            load_vocabulary(definitions)

    def test_ambiguous_alias_requires_context_clues(self):
        definitions = [
            {
                "id": "go-language",
                "canonical_name": "Go",
                "aliases": [],
                "context_required_aliases": {"Go": []},
            }
        ]

        with self.assertRaisesRegex(VocabularyValidationError, "non-empty text clues"):
            load_vocabulary(definitions)

    def test_context_rule_must_reference_a_known_alias(self):
        definitions = [
            {
                "id": "go-language",
                "canonical_name": "Go",
                "aliases": [],
                "context_required_aliases": {"Golang": ["programming"]},
            }
        ]

        with self.assertRaisesRegex(VocabularyValidationError, "must refer"):
            load_vocabulary(definitions)

    def test_context_rule_cannot_be_duplicated_under_normalization(self):
        definitions = [
            {
                "id": "go-language",
                "canonical_name": "Go",
                "aliases": [],
                "context_required_aliases": {
                    "Go": ["programming"],
                    "go": ["language"],
                },
            }
        ]

        with self.assertRaisesRegex(VocabularyValidationError, "is ambiguous"):
            load_vocabulary(definitions)
