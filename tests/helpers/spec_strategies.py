"""Hypothesis strategies that generate valid strategy specs as plain dicts.

Shared by the spec tests and, later, the backtester's no-look-ahead property tests.
Every generated spec is valid by construction; tests assert that, so a mistake here
shows up as a failure and not as silently filtered examples.
"""

from __future__ import annotations

from typing import Any

from hypothesis import strategies as st

PRICES = ["open", "high", "low", "close"]
INPUTS = [*PRICES, "volume"]
COMPARISON_OPS = ["gt", "lt", "ge", "le", "cross_above", "cross_below"]

Spec = dict[str, Any]


def _period_indicator(kind: str, low: int, high: int) -> st.SearchStrategy[Spec]:
    return st.fixed_dictionaries(
        {
            "type": st.just(kind),
            "input": st.sampled_from(INPUTS),
            "params": st.fixed_dictionaries({"period": st.integers(low, high)}),
        }
    )


@st.composite
def _macd(draw: st.DrawFn) -> Spec:
    fast = draw(st.integers(2, 100))
    slow = draw(st.integers(max(fast + 1, 3), 400))
    return {
        "type": "macd",
        "input": draw(st.sampled_from(INPUTS)),
        "params": {"fast": fast, "slow": slow, "signal": draw(st.integers(2, 100))},
        "output": draw(st.sampled_from(["line", "signal", "hist"])),
    }


_bbands = st.fixed_dictionaries(
    {
        "type": st.just("bbands"),
        "input": st.sampled_from(INPUTS),
        "params": st.fixed_dictionaries(
            {
                "period": st.integers(5, 400),
                "k": st.floats(0.5, 4.0, allow_nan=False).map(lambda k: round(k, 3)),
            }
        ),
        "output": st.sampled_from(["upper", "middle", "lower"]),
    }
)

indicator_bodies: st.SearchStrategy[Spec] = st.one_of(
    _period_indicator("sma", 2, 400),
    _period_indicator("ema", 2, 400),
    _period_indicator("rsi", 2, 100),
    _period_indicator("roc", 1, 400),
    _period_indicator("stddev", 2, 400),
    _period_indicator("zscore", 5, 400),
    _period_indicator("atr", 2, 100),
    _period_indicator("highest", 2, 400),
    _period_indicator("lowest", 2, 400),
    _macd(),
    _bbands,
)

_lags = st.one_of(st.just(0), st.integers(0, 20))
_consts = st.one_of(
    st.integers(-100, 100),
    st.floats(-1000, 1000, allow_nan=False, allow_infinity=False),
)


@st.composite
def _operand(draw: st.DrawFn, ids: list[str], allow_const: bool) -> Spec:
    kinds = ["ref", "ref", "price"] + (["const"] if allow_const else [])
    kind = draw(st.sampled_from(kinds))
    if kind == "const":
        return {"const": draw(_consts)}
    operand: Spec = (
        {"ref": draw(st.sampled_from(ids))}
        if kind == "ref"
        else {"price": draw(st.sampled_from(PRICES))}
    )
    lag = draw(_lags)
    if lag or draw(st.booleans()):
        operand["lag"] = lag
    return operand


@st.composite
def _comparison(draw: st.DrawFn, ids: list[str]) -> Spec:
    # The left side is never a constant, so no comparison is const against const.
    return {
        "op": draw(st.sampled_from(COMPARISON_OPS)),
        "left": draw(_operand(ids, allow_const=False)),
        "right": draw(_operand(ids, allow_const=True)),
    }


@st.composite
def _condition(draw: st.DrawFn, ids: list[str], depth: int) -> Spec:
    """A tree of at most ``depth`` levels holding at most three comparisons."""
    shape = draw(st.sampled_from(["cmp", "cmp", "logical", "not"])) if depth > 1 else "cmp"
    if shape == "cmp":
        return draw(_comparison(ids))
    if shape == "not":
        return {"op": "not", "arg": draw(_comparison(ids))}
    args = [draw(_comparison(ids)), draw(_comparison(ids))]
    if depth > 2 and draw(st.booleans()):
        args[0] = {"op": "not", "arg": args[0]}
    if draw(st.booleans()):
        args.append(draw(_comparison(ids)))
    return {"op": draw(st.sampled_from(["and", "or"])), "args": args}


def _refs(node: Any) -> set[str]:
    if isinstance(node, dict):
        found = {node["ref"]} if "ref" in node else set()
        return found.union(*(_refs(value) for value in node.values()))
    if isinstance(node, list):
        return set().union(*(_refs(item) for item in node))
    return set()


@st.composite
def spec_dicts(draw: st.DrawFn) -> Spec:
    """A valid spec: 1-4 indicators, every one of them used, at most 12 comparisons."""
    bodies = draw(st.lists(indicator_bodies, min_size=1, max_size=4))
    ids = [f"ind_{n}" for n in range(len(bodies))]
    direction = draw(st.sampled_from(["long_only", "long_short"]))

    spec: Spec = {
        "spec_version": 1,
        "name": draw(st.text(min_size=1, max_size=20)),
        "direction": direction,
        "entry": draw(_condition(ids, 3)),
        "exit": draw(_condition(ids, 3)),
    }
    if direction == "long_short":
        spec["short_entry"] = draw(_condition(ids, 2))
        spec["short_exit"] = draw(_condition(ids, 2))
    if draw(st.booleans()):
        spec["description"] = draw(st.text(max_size=30))

    trees = [spec[k] for k in ("entry", "exit", "short_entry", "short_exit") if k in spec]
    used = _refs(trees)
    if not used:
        spec["exit"] = {"op": "gt", "left": {"ref": ids[0]}, "right": {"const": 0}}
        used = {ids[0]}
    spec["indicators"] = [
        {"id": name, **body} for name, body in zip(ids, bodies, strict=True) if name in used
    ]

    risk = {
        "stop_loss_pct": draw(st.none() | st.sampled_from([0.5, 2.5, 5, 10, 50])),
        "take_profit_pct": draw(st.none() | st.sampled_from([0.5, 7.5, 20, 200])),
        "max_holding_days": draw(st.none() | st.integers(1, 250)),
    }
    if draw(st.booleans()):
        spec["risk"] = risk
    return spec
