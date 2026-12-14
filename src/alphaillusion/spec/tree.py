"""Walking condition trees. Shared by validation, canonicalisation and complexity."""

from __future__ import annotations

from collections.abc import Iterator

from alphaillusion.spec.schema import (
    Comparison,
    Logical,
    Not,
    StrategySpec,
)

ConditionNode = Comparison | Logical | Not


def condition_trees(spec: StrategySpec) -> list[ConditionNode]:
    """The spec's condition trees that are present, in a fixed order."""
    trees = [spec.entry, spec.exit, spec.short_entry, spec.short_exit]
    return [tree for tree in trees if tree is not None]


def iter_comparisons(node: ConditionNode) -> Iterator[Comparison]:
    """Every comparison node under ``node``, depth first, left to right."""
    if isinstance(node, Comparison):
        yield node
    elif isinstance(node, Logical):
        for arg in node.args:
            yield from iter_comparisons(arg)
    else:
        yield from iter_comparisons(node.arg)


def condition_depth(node: ConditionNode) -> int:
    """Nodes on the longest path from ``node`` down to a comparison (D33).

    A lone comparison has depth 1; ``and(a, b)`` of two comparisons has depth 2.
    """
    if isinstance(node, Comparison):
        return 1
    if isinstance(node, Logical):
        return 1 + max(condition_depth(arg) for arg in node.args)
    return 1 + condition_depth(node.arg)
