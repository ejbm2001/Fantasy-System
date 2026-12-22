"""Shared scoring-format identifiers used by D.N.A. decision services."""
from enum import Enum


class ScoringFormat(str, Enum):
    PPR = "ppr"
    HALF_PPR = "half_ppr"
    NON_PPR = "non_ppr"
    CUSTOM = "custom"
