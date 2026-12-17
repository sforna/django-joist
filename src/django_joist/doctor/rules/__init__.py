"""The rule set: seventeen deterministic structural checks.

Grouped by category rather than one file per rule; every class mirrors a
reference rule of the same name and code number (with the JOIST- prefix).
"""

from .indexes import (
    DuplicateIndex,
    ForeignKeyWithoutIndex,
    IndexDuplicatingPrimaryKey,
    MissingUniqueConstraint,
    RedundantPrefixIndex,
    UnindexedSoftDelete,
)
from .integrity import (
    DuplicateForeignKey,
    ForeignKeyPointsAtWrongTable,
    ForeignKeyTypeMismatch,
    InvalidReferencedKey,
    LikelyMissingForeignKey,
    MissingPrimaryKey,
    PivotWithoutUniqueKey,
    PolymorphicWithoutIndex,
)
from .types import BooleanAsString, MoneyAsFloat, UuidAsVarchar

__all__ = [
    "BooleanAsString",
    "DuplicateForeignKey",
    "DuplicateIndex",
    "ForeignKeyPointsAtWrongTable",
    "ForeignKeyTypeMismatch",
    "ForeignKeyWithoutIndex",
    "IndexDuplicatingPrimaryKey",
    "InvalidReferencedKey",
    "LikelyMissingForeignKey",
    "MissingPrimaryKey",
    "MissingUniqueConstraint",
    "MoneyAsFloat",
    "PivotWithoutUniqueKey",
    "PolymorphicWithoutIndex",
    "RedundantPrefixIndex",
    "UnindexedSoftDelete",
    "UuidAsVarchar",
]
