"""Small data structures shared by the skill extraction modules."""

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class SkillDefinition:
    """One canonical skill name and its known aliases."""

    skill_id: str
    canonical_name: str
    aliases: Tuple[str, ...]
    skill_type: str = "technical"
    context_required_aliases: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()

    def required_context_for(self, alias_text):
        """Return context clues required for an ambiguous alias, if any."""
        for alias, clues in self.context_required_aliases:
            if alias.casefold() == alias_text.casefold():
                return clues
        return ()


@dataclass(frozen=True)
class SkillAlias:
    """An alias mapped to exactly one canonical skill."""

    text: str
    normalized: str
    skill_id: str
    canonical_name: str
    skill_type: str = "technical"
    required_context: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Vocabulary:
    """Validated definitions and alias lookup data."""

    definitions: Tuple[SkillDefinition, ...]
    aliases: Tuple[SkillAlias, ...]


@dataclass(frozen=True)
class SkillMention:
    """One occurrence in source text, recognized or preserved for review."""

    surface_text: str
    start: int
    end: int
    context: str
    status: str
    extraction_method: str
    section: str = "Uncategorized"
    section_heading: Optional[str] = None
    skill_id: Optional[str] = None
    canonical_name: Optional[str] = None
    matched_alias: Optional[str] = None
    requirement_class: Optional[str] = None
    classification_reason: Optional[str] = None
    review_reason: Optional[str] = None
    evidence_type: Optional[str] = None
    skill_type: str = "technical"


@dataclass(frozen=True)
class CanonicalSkill:
    """A deduplicated skill with every source occurrence retained."""

    skill_id: str
    canonical_name: str
    mentions: Tuple[SkillMention, ...]
    skill_type: str = "technical"


@dataclass(frozen=True)
class ExtractionResult:
    """All mentions plus a separate canonical-skill view."""

    mentions: Tuple[SkillMention, ...]

    @property
    def unknown_candidates(self):
        """Return unrecognized phrases without treating them as confirmed skills."""
        return tuple(mention for mention in self.mentions if mention.status == "candidate")

    @property
    def canonical_skills(self):
        """Group recognized mentions by canonical ID without losing occurrences."""
        grouped = {}
        for mention in self.mentions:
            if mention.status != "recognized" or mention.skill_id is None:
                continue
            grouped.setdefault(mention.skill_id, []).append(mention)

        return tuple(
            CanonicalSkill(
                skill_id=skill_id,
                canonical_name=items[0].canonical_name,
                mentions=tuple(items),
                skill_type=items[0].skill_type,
            )
            for skill_id, items in sorted(grouped.items())
        )
