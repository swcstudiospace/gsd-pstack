# Phase 52 plan

Lane C (events):
1. `dispatch_events.py`: optional `steps` in `_build_fields`, `_validate_event` reader,
   reducer unit `steps` (default None), docstrings.
2. `fanout_dispatch.py`: join `ident` includes `workbooks` when K>1; pass `steps`
   (workbook+ok projection) to the three post-verification emits for K>1.
3. Tests: `test_dispatch_events.py` (validation, tolerance, reduction, pinned unit shapes),
   `test_multiwb_observability.py` (real join log carries workbooks+steps, reducer, runtree).

Lane D (render/trace):
4. `dispatch_runtree.py`: per-workbook node status from steps; docstring.
5. `dispatch_trace.py`: `steps_consistent` invariant (reads reduced event model via sibling
   loader; missing/old log passes); docstring; tests in `test_dispatch_trace.py` +
   `test_dispatch_runtree.py`.

Acceptance: full suite passes; K==1 event/runtree output unchanged; multi-workbook join
failure shows the failing workbook status in the built tree.
