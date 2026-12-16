"""Paracosm game engine.

Code owns identity, storage, dice, limits and money. The model only writes prose and
proposes choices inside a schema; it has no tools and never names a path.
"""

__version__ = "0.1.0"

# Bumped whenever prompts, schemas or rules change in a way a running campaign can feel.
# Every campaign and every button records the version it was made under.
RULES_VERSION = 1
