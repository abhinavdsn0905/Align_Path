"""Deterministic candidate-to-job skill assessment."""

from .matching import assess_candidate
from .types import AssessmentResult

__all__ = ["AssessmentResult", "assess_candidate"]
