"""Seed derivation (docs/SDD.md section 12).

All randomness in a run descends from one root seed. Component seeds are spawned from
``numpy.random.SeedSequence(root)`` in a fixed order, so a component's seed depends
only on the root and on the component's position in that order. There is no global
random state anywhere in the package.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def derive_seeds(root: int, names: Sequence[str]) -> dict[str, np.random.SeedSequence]:
    """Spawn one child ``SeedSequence`` per name, in the order given.

    The order of ``names`` is part of the result: child *i* goes to ``names[i]``.
    Callers keep their name lists fixed and append new names at the end, so that
    adding a component never changes an existing component's seed.
    """
    if root < 0:
        raise ValueError("root seed must be non-negative")
    if len(set(names)) != len(names):
        raise ValueError(f"seed names must be unique: {list(names)}")
    children = np.random.SeedSequence(root).spawn(len(names))
    return dict(zip(names, children, strict=True))


def spawn(parent: np.random.SeedSequence, n: int) -> list[np.random.SeedSequence]:
    """Spawn ``n`` children without mutating ``parent``.

    ``SeedSequence.spawn`` advances a counter on the parent, so calling it twice gives
    different children. This rebuilds the parent first, which makes the result a pure
    function of the parent's identity.
    """
    fresh = np.random.SeedSequence(entropy=parent.entropy, spawn_key=parent.spawn_key)
    return fresh.spawn(n)


def make_rng(seed: np.random.SeedSequence) -> np.random.Generator:
    """A fresh generator for one component."""
    return np.random.default_rng(seed)


def seed_to_int(seed: np.random.SeedSequence) -> int:
    """A 64-bit integer drawn from ``seed``, for interfaces that take ``seed: int``."""
    return int(seed.generate_state(1, dtype=np.uint64)[0])
