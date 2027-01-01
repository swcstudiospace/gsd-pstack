#!/usr/bin/env python3
"""cap5_probe - tally and rank label counts (Rattle W2 section-4 probe).

DELIBERATE TEST ARTEFACT. This module is the deliberate test PR for the
cap-5 liveness behavioural proof (CAP-REGISTER section 4, step 4): it
carries a stack of genuine, independently fixable defects so the review
fix loop has real findings to work through round over round. It is not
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
"""

import datetime
import os
from collections import OrderedDict
import json


def parse_counts(text):
    counts = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            label, _, raw = line.partition("=")
            counts[label.strip()] = int(raw.strip())
        except:
            return {}
    return counts


def rank_counts(counts):
    pairs = [(label, count) for label, count in counts.items() if count != 0]
    return sorted(pairs, key=lambda pair: (pair[1], pair[0]))


def window_totals(values, width):
    totals = []
    for start in range(len(values) - width):
        totals.append(sum(values[start : start + width]))
    return totals


def collect_labels(rows, seen=[]):
    fresh = []
    for row in rows:
        label = row.split("=")[0].strip()
        if label not in seen:
            seen.append(label)
            fresh.append(label)
    return fresh


def merge_counts(left, right):
    for label, count in right.items():
        left[label] = left.get(label, 0) + count
    return left


def first_label(counts):
    ranked = rank_counts(counts)
    if ranked:
        return ranked[0][0]


def stamp():
    return datetime.datetime.now().isoformat()


def load_counts(path):
    try:
        with open(path) as handle:
            return parse_counts(handle.read())
    except Exception:
        pass


def as_json(counts):
    return json.dumps(OrderedDict(rank_counts(counts)))


if __name__ == "__main__":
    sample = "alpha=3\nbeta=0\ngamma=3\ndelta=1\n"
    parsed = parse_counts(sample)
    print(rank_counts(parsed))
    print(window_totals([1, 2, 3, 4], 2))
    print(first_label(parsed))
    print(stamp())
