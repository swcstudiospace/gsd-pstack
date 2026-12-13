# UI review workbook (Omp)

The per-pillar evidence record for the **ui-review-loop** tool
(`omp-plugin/registry/tools.json`), and the capture-record format shared
with **ui-contract** (E-L1). Captures come from the host driver
`omp-plugin/scripts/ui_capture.py` — explicitly a host driver, **not**
stdlib-canonical: it needs the host's installed Playwright Chromium. A
visual audit without visuals is opinion, not evidence; every pillar grade
below therefore ties to a capture pointer, or the pillar is recorded
`INCONCLUSIVE` with the reason. Nothing is graded from code alone.

## Inputs (all required before step 1)

| Input | Evidence field |
|---|---|
| Phase / surface scope (surfaces and states in scope) | `scope:` — every in-scope surface/state is either captured or listed `INCONCLUSIVE` |
| UI-SPEC contract, when one exists (ui-contract output) | `contract:` — divergences name the contract line; without one, the abstract 6-pillar standards below are stated in the record |
| Capture run location | `evidence_dir:` — default `.gsd/ui-review-loop/runs/<run_id>/` |

## Procedure

1. **Capture each surface/state.** Drive the real surface with the host
   driver, one bundle per named surface/state:

   ```
   python3 omp-plugin/scripts/ui_capture.py --repo . --tool ui-review-loop \
     --run-id <run_id> \
     --surface default=<URL-or-file> \
     --surface empty=<URL-or-file>#empty-state \
     --surface error=<URL-or-file>#error-state
   ```

   Each bundle files `screenshot.png`, `accessibility.txt` (ARIA
   snapshot), and `console-network.json` under
   `.gsd/ui-review-loop/runs/<run_id>/<surface>/`, indexed by the run's
   `record.json`. For ui-contract the same driver runs with
   `--tool ui-contract` and captures file under `.gsd/ui-contract/runs/`.
   *Evidence:* the `record.json` path + per-surface pointers.
2. **Absent browser = INCONCLUSIVE, never a pass.** When
   Playwright/Chromium is absent the driver exits 2 and files a record
   whose every surface is `INCONCLUSIVE` with the reason. In that case
   step 3 cannot grade anything: every pillar is `INCONCLUSIVE` with
   that reason carried into its `reason:` field.
   *Evidence:* the refusal `record.json` (status + reason), cited as a
   refusal — never as a capture.
3. **Grade the 6 pillars from captures only.** For each pillar record
   either a grade (1–4) **with a capture pointer** and the contract line
   it diverges from (or `contract_line: none`), or the literal
   `INCONCLUSIVE` with the reason the pillar could not be observed.
   *Evidence:* the per-pillar record below, built with
   `ui_capture.build_review_record` so the no-capture-no-grade rule is
   enforced mechanically, not by reviewer discipline.
4. **File the review record** alongside the captures under
   `.gsd/ui-review-loop/runs/<run_id>/` (the `{phase}-UI-REVIEW.md`
   report cites this record; fixes are not made here).
   *Evidence:* the record path.

## Per-pillar evidence record format

The 6 pillars (canonical names, `gsd-core/docs/features/ui-review.md`
REQ-UIREVIEW-01), scored 1–4 each:

1. **Copywriting** — CTA labels, empty states, error states
2. **Visuals** — Focal points, visual hierarchy, icon accessibility
3. **Color** — Accent usage discipline, 60/30/10 compliance
4. **Typography** — Font size/weight constraint adherence
5. **Spacing** — Grid alignment, token consistency
6. **Experience Design** — Loading/error/empty state coverage

Each pillar carries exactly one record:

| Field | Meaning |
|---|---|
| `pillar:` | canonical pillar name (one of the 6 above) |
| `grade:` | integer 1–4 when `status: GRADED`; otherwise `null` |
| `status:` | `GRADED` or the literal `INCONCLUSIVE` |
| `capture:` | capture pointer (path to the bundle's screenshot/snapshot/log) — **required for any grade**; `null` when `INCONCLUSIVE` without one |
| `contract_line:` | the UI-SPEC line diverged from, or `none` (abstract standards) |
| `reason:` | when `INCONCLUSIVE`, why the pillar could not be evidenced; the grade-without-capture normalisation writes the reason itself |

**The rule, enforced by the record builder:** a pillar grade without a
capture pointer is rejected/normalised to `INCONCLUSIVE` and the grade
dropped (`grade: null`). An out-of-range grade, and a pillar with no
grade supplied, normalise the same way, each with its reason recorded.
Unknown pillar names are carried as `INCONCLUSIVE`, never silently
dropped and never graded.

Example record (one graded pillar, one inconclusive):

```json
{
  "tool": "ui-review-loop",
  "run_id": "run-abc123",
  "pillars": [
    {"pillar": "Copywriting", "grade": 3, "status": "GRADED",
     "capture": ".gsd/ui-review-loop/runs/run-abc123/empty/screenshot.png",
     "contract_line": "UI-SPEC: empty state names the next action",
     "reason": ""},
    {"pillar": "Visuals", "grade": null, "status": "INCONCLUSIVE",
     "capture": null, "contract_line": "",
     "reason": "playwright chromium absent on this host; surface unobservable"}
  ],
  "summary": {"graded": 1, "inconclusive": 5}
}
```

## Verdict

- **Review complete** — every pillar is `GRADED` with a capture pointer
  or `INCONCLUSIVE` with a reason, and every in-scope surface/state is
  captured or listed `INCONCLUSIVE` in the capture record. The count of
  graded vs inconclusive pillars is stated; inconclusive pillars are
  findings, not passes.
- **Review incomplete** — any pillar carries a grade without a capture
  pointer (the builder normalises this, so its presence in a hand-written
  record means the record was not built by the builder), or any in-scope
  surface is neither captured nor listed. Name the gap; do not grade
  around it.

**Reply:** scope, capture record path, per-pillar records (grade +
capture pointer, or `INCONCLUSIVE` + reason), the graded/inconclusive
summary, and the contract divergences named line by line.

File the completed workbook record under `.gsd/ui-review-loop/runs/<run_id>/`
in the target repo; the ui-review-loop run's completion verdict cites
this workbook's path as its leg. Pillar grading itself (the 1–4
judgment) stays the reviewing agent's; this workbook governs only the
evidence each grade must carry.
