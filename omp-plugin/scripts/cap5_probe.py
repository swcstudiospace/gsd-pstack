#!/usr/bin/env python3
"""cap5_probe - tally and rank label counts (Rattle W2 section-4 probe).

DELIBERATE TEST ARTEFACT. This module is the deliberate test PR for the
cap-5 liveness behavioural proof (CAP-REGISTER section 4, step 4): it
carries genuine, independently fixable defects so the review fix loop
has real findings to work through round over round. It is not
production code, and the pull request carrying it is never merged.

Spec - the behaviour the implementation below is supposed to have:

- parse_counts(text): parse "label=count" lines into a dict. Blank lines
  are skipped. A malformed line raises ValueError naming the line.
- rank_counts(counts): return (label, count) pairs sorted by count
  descending, ties broken by label ascending. Zero counts are kept.
- window_totals(values, width): the sum of every contiguous window of
  length `width`, including the final window.
- collect_labels(rows, seen): return the labels from `rows` that are not
  already in `seen`, in first-seen order. Each call is independent: no
  state is carried between calls.
- merge_counts(left, right): return a new dict with the counts of both
  inputs summed per label. Neither input is mutated.
- first_label(counts): the highest-ranked label, or None when the dict
  is empty.
- stamp(): the current time as an ISO-8601 string with a UTC offset.
- median_count(values): the median of the values - the middle value
  for an odd count; for an even count, the mean of the two middle
  values. Empty input raises ValueError.
- top_labels(counts, n): the labels of the n highest-ranked entries;
  when a tie straddles the cutoff, every tied label is included, so
  the result may hold more than n labels. n <= 0 returns an empty list.
- normalise(counts): scale the counts so they sum to 1.0. An empty
  dict returns an empty dict; when the total is zero, return a copy
  of the input with float values, unchanged.
- label_union(left, right): the sorted list of the distinct labels
  that appear in either dict.
- count_delta(before, after): the per-label change (after minus
  before) for every label appearing in either dict; labels whose
  count did not change are omitted.
"""

import datetime
import json
from collections import OrderedDict


def parse_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        label, sep, raw = line.partition("=")
        try:
            if not sep:
                raise ValueError(f"malformed line (no '='): {line!r}")
            counts[label.strip()] = int(raw.strip())
        except ValueError as exc:
            raise ValueError(f"malformed line {line!r}: {exc}") from exc
    return counts


def rank_counts(counts: dict[str, int]) -> list[tuple[str, int]]:
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))


def window_totals(values: list[int], width: int) -> list[int]:
    return [sum(values[start : start + width]) for start in range(len(values) - width + 1)]


def collect_labels(rows: list[str], seen: list[str] | None = None) -> list[str]:
    known = list(seen) if seen is not None else []
    fresh: list[str] = []
    for row in rows:
        label = row.split("=")[0].strip()
        if label not in known:
            known.append(label)
            fresh.append(label)
    return fresh


def merge_counts(left: dict[str, int], right: dict[str, int]) -> dict[str, int]:
    merged = dict(left)
    for label, count in right.items():
        merged[label] = merged.get(label, 0) + count
    return merged


def first_label(counts: dict[str, int]) -> str | None:
    ranked = rank_counts(counts)
    if ranked:
        return ranked[0][0]
    return None


def stamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def load_counts(path: str) -> dict[str, int]:
    with open(path) as handle:
        return parse_counts(handle.read())


def as_json(counts: dict[str, int]) -> str:
    return json.dumps(OrderedDict(rank_counts(counts)))


def median_count(values: list[int]) -> float:
    if not values:
        raise ValueError("median of an empty sequence")
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2


def top_labels(counts: dict[str, int], n: int) -> list[str]:
    if n <= 0:
        return []
    ranked = rank_counts(counts)
    if len(ranked) <= n:
        return [label for label, _ in ranked]
    cutoff = ranked[n - 1][1]
    return [label for label, count in ranked if count >= cutoff]


def normalise(counts: dict[str, int]) -> dict[str, float]:
    if not counts:
        return {}
    total = sum(counts.values())
    if total == 0:
        return {label: float(count) for label, count in counts.items()}
    return {label: count / total for label, count in counts.items()}


def label_union(left: dict[str, int], right: dict[str, int]) -> list[str]:
    return sorted(set(left) | set(right))


def count_delta(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    return {label: after[label] - before.get(label, 0) for label in after}


if __name__ == "__main__":
    sample = "alpha=3\nbeta=0\ngamma=3\ndelta=1\n"
    parsed = parse_counts(sample)
    print(rank_counts(parsed))
    print(window_totals([1, 2, 3, 4], 2))
    print(first_label(parsed))
    print(median_count([1, 2, 3, 4]))
    print(top_labels(parsed, 1))
    print(normalise(parsed))
    print(label_union(parsed, {"gamma": 1, "epsilon": 2}))
    print(count_delta(parsed, {"alpha": 5, "delta": 1}))
    print(stamp())
