"""Load and validate the small, editable skill vocabulary."""

import json
import re
from pathlib import Path

from .normalization import normalize_alias_key
from .types import SkillAlias, SkillDefinition, Vocabulary


VOCABULARY_PATH = Path(__file__).parent / "data" / "skill_vocabulary.json"


class VocabularyValidationError(ValueError):
    """Raised when vocabulary IDs or aliases cannot be resolved safely."""


def load_vocabulary(definitions=None):
    """Load the bundled JSON vocabulary or validate supplied definitions.

    ``definitions`` is primarily useful for focused tests and future editorial
    tooling. Each definition has an ID, canonical name, aliases, and optional
    context clues for aliases such as the programming language "Go".
    """
    if definitions is None:
        try:
            data = json.loads(VOCABULARY_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise VocabularyValidationError("The skill vocabulary could not be loaded.") from exc
        definitions = data.get("skills") if isinstance(data, dict) else None

    if not isinstance(definitions, list):
        raise VocabularyValidationError("The vocabulary must contain a list of skills.")

    errors = []
    parsed_definitions = []
    seen_ids = set()
    alias_owners = {}

    for index, item in enumerate(definitions):
        if not isinstance(item, dict):
            errors.append(f"Skill entry {index + 1} must be an object.")
            continue

        skill_id = item.get("id")
        canonical_name = item.get("canonical_name")
        aliases = item.get("aliases", [])
        skill_type = item.get("skill_type", "technical")
        context_rules = item.get("context_required_aliases", {})

        if skill_type not in {"technical", "soft"}:
            errors.append(f"Skill '{skill_id}' has an invalid skill_type.")
            continue

        if not isinstance(skill_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", skill_id):
            errors.append(f"Skill entry {index + 1} has an invalid ID.")
            continue
        id_key = skill_id.casefold()
        if id_key in seen_ids:
            errors.append(f"Duplicate skill ID: {skill_id}.")
        seen_ids.add(id_key)

        if not isinstance(canonical_name, str) or not canonical_name.strip():
            errors.append(f"Skill '{skill_id}' needs a canonical name.")
            continue
        if not isinstance(aliases, list) or not all(isinstance(alias, str) for alias in aliases):
            errors.append(f"Aliases for '{skill_id}' must be a list of text values.")
            continue
        if not isinstance(context_rules, dict):
            errors.append(f"Context rules for '{skill_id}' must be an object.")
            continue

        alias_texts = [canonical_name, *aliases]
        local_alias_keys = set()
        for alias_text in alias_texts:
            key = normalize_alias_key(alias_text) if isinstance(alias_text, str) else ""
            if not key:
                errors.append(f"Skill '{skill_id}' contains an empty alias.")
                continue
            if key in local_alias_keys:
                errors.append(f"Skill '{skill_id}' repeats alias '{alias_text}'.")
                continue
            local_alias_keys.add(key)
            owner = alias_owners.get(key)
            if owner is not None and owner != skill_id:
                errors.append(
                    f"Alias '{alias_text}' maps to both '{owner}' and '{skill_id}'."
                )
                continue
            alias_owners[key] = skill_id

        clean_context_rules = []
        seen_context_aliases = set()
        for alias_text, clues in context_rules.items():
            key = normalize_alias_key(alias_text) if isinstance(alias_text, str) else ""
            if key not in local_alias_keys:
                errors.append(
                    f"Context rule '{alias_text}' for '{skill_id}' must refer to one of its aliases."
                )
                continue
            if key in seen_context_aliases:
                errors.append(
                    f"Context rule for alias '{alias_text}' is ambiguous in '{skill_id}'."
                )
                continue
            seen_context_aliases.add(key)
            if not isinstance(clues, list) or not clues or not all(
                isinstance(clue, str) and clue.strip() for clue in clues
            ):
                errors.append(
                    f"Context rule '{alias_text}' for '{skill_id}' needs non-empty text clues."
                )
                continue
            clean_context_rules.append((alias_text, tuple(clues)))

        parsed_definitions.append(
            SkillDefinition(
                skill_id=skill_id,
                canonical_name=canonical_name.strip(),
                aliases=tuple(alias.strip() for alias in aliases),
                skill_type=skill_type,
                context_required_aliases=tuple(clean_context_rules),
            )
        )

    if errors:
        raise VocabularyValidationError(" ".join(errors))

    alias_records = []
    for definition in parsed_definitions:
        context_map = {
            normalize_alias_key(alias): clues
            for alias, clues in definition.context_required_aliases
        }
        for alias_text in (definition.canonical_name, *definition.aliases):
            alias_records.append(
                SkillAlias(
                    text=alias_text,
                    normalized=normalize_alias_key(alias_text),
                    skill_id=definition.skill_id,
                    canonical_name=definition.canonical_name,
                    skill_type=definition.skill_type,
                    required_context=context_map.get(normalize_alias_key(alias_text), ()),
                )
            )

    return Vocabulary(
        definitions=tuple(parsed_definitions),
        aliases=tuple(alias_records),
    )
