# Pilot acceptance resolution

This packet resolves the two daily-first assurance topics for the saved XOM/XLE
2024-12-09..2026-12-08 dataset through an explicit, versioned review candidate.
It does not rewrite the old acquisition status, D7 tables or D8 findings. The
owner must review/merge this policy before treating its candidate as accepted.
No generic override, ticker-only inference or relaxed financial validation exists.

## What was established

### Legacy timestamp disposition

The primary acquisition originally quarantined its XOM and XLE daily partitions
covering 2026-11-22..2026-12-08. Both diagnostics contained exactly
unexpected_daily_session and unexpected_daily_timestamp. The December 7 vendor
change moves the label's start from midnight Eastern to 21:00 on the preceding
calendar date. D5 already revalidated these retained pages with the versioned
aggregates-day-et-overnight-20261207-v1 contract.

The resolution independently verifies D7's complete raw-to-table/audit replay and
requires every source task to be complete except those exact two primary daily
quarantines. It requires included, reason-free normalization outcomes, every
expected row and no duplicate accounting. Other failures, missing sessions,
incomplete action/reference queries or unexplained source states fail closed.
Original status and full diagnostics remain in proofs.json; only the precise old
finding IDs receive a superseding disposition.

### Documentary identity continuity

This is a reviewed pilot policy, not a complete daily security master or a promise
of independent vendor-event completeness. It combines date-specific captured
reference pages with primary issuer documentation. It does not infer an interval
from endpoint samples alone. The owner reviews this finite documentary basis as
part of the PR; independent legal review or all-session master coverage is not
claimed.

XOM has a real successor transaction inside the window. The issuer-hosted
[July 1, 2026 Form 8-K12B](https://investor.exxonmobil.com/sec-filings/all-sec-filings/content/0001193125-26-291990/d71068d8k12b.htm)
records ExxonMobil Holdings Corporation succeeding Exxon Mobil Corporation and
an exchange of one new share for each outstanding old share. It distinguishes
the July 1 legal effective date from the expected July 2 successor trading date.
The documented exchange adds no economic share multiplier or cash adjustment to
the existing return series. Legal-entity identities are not asserted to be equal.

Seven provider reference requests captured XOM at the requested start/end,
June 30, July 1 and July 2, and XLE at the requested start/end. These requests all
succeeded on the existing subscription. The XOM share-class FIGI changes at the
successor trading boundary. The July 2 CIK still identifies the predecessor even
though the successor share-class/name are returned: the observed field mismatch
is retained, and the issuer filing supplies the legal bridge. July 1's composite
FIGI also changes without changing that day's predecessor share-class FIGI;
composite FIGI alone is not a split factor or permanent share identity.

XLE retains the same observed CIK, composite FIGI and share-class FIGI at the
window boundaries while its name changes. The primary
[State Street fund page](https://www.ssga.com/us/en/institutional/etfs/state-street-energy-select-sector-spdr-etf-xle)
corroborates the same fund's identity, inception and listing metadata. Provider
list_date changes between listing and inception dates; the resolution preserves
this discrepancy rather than asserting a new security or inventing aliases.
The existing supported split and distributions keep their original D6/D7 units.

The primary documents are frozen locally with exact byte hashes and source URLs.
Their hashes and reference-observation hashes are pinned in the installed
contracts/pilot_acceptance_policy.json. Raw provider values/documents remain
private; only hashes and reviewed primary-source facts enter Git. A changed
response/document requires a new reviewed policy, not silent refresh. Direct SEC
HTTP retrieval was denied; the same XOM filing was captured from the issuer's
public mirror. No denial was bypassed and no new market-data provider was added.

## Candidate and capability semantics

The result binds the dataset, selected audit, all original source snapshot hashes,
new reference snapshot hashes, pinned document/policy hashes and active source.
Acceptance IDs derive from those inputs, excluding output hashes, local paths and
clocks. The separately sealed manifest hashes acceptance.json, proofs.json and
index.html. Outputs are staged, fsynced and atomically published under a store
lock; byte-identical reruns reuse them, and corruption/overwrite fails closed.
The manifest schema is pilot_acceptance_manifest.schema.json; the result/proof
payloads use version 1 and are regenerated/compared exactly on every rerun.

The original finding IDs remain present in resolved_findings with the exact
resolution type. All unrelated findings remain in remaining_findings. Effective
capabilities remove only those verified IDs from original blocker sets. Prices,
returns, counts, envelopes, all other errors and all warnings are unchanged.
Daily raw-price/return/alignment gates can become ready; incomplete minute
coverage remains blocked. This is a conditional reviewed pilot release, not
certification of auction fills, all vendor events or historical availability.

A successful command returns daily_candidate_ready=true and exits 0. It always
reports real_data_accepted=false and candidate_requires_owner_review: generating
proof is not human acceptance. PR merge/owner acceptance must be recorded separately
with this exact acceptance ID and policy revision in the tracker/release receipt;
it does not mutate the old D7/D8 readiness flags. Downstream work must explicitly
select the reviewed acceptance ID alongside the original dataset/audit IDs, rather
than trusting an old report to have changed. Exit 5 means unresolved daily blockers
remain. Missing/tampered/unsupported evidence or storage failure returns a sanitized
pilot_resolution_integrity_failed and exit 6; no network or credential fallback.

## Repeat the offline resolution

With the existing locked Conda environment and this source installed:

```sh
cd /Users/sidrana/Projects/drift
conda activate drift
PIP_NO_INDEX=1 python -m pip install --no-deps --no-build-isolation .
python -m drift_data resolve-pilot --config configs/data_v1.toml \
  --dataset 2e54d3190717fd8c1f9b33bebf2bc45d61a2550c01c069005024e88f1a5dc34f \
  --audit c955cbc4ee1eee6610494431931be1e96d40c9720bbf4b54035c0f588291549f \
  --identity-receipt configs/reports/resumption/IDENTITY_RESOLUTION_PROBE.json \
  --identity-receipt configs/reports/resumption/IDENTITY_RESOLUTION_BOUNDARY_PROBE.json \
  --documents configs/reports/resumption/identity-documents
```

Local output is reports/<dataset>/acceptances/<acceptance_id>/ relative to the
configured reports root. index.html is an escaped, self-contained review report;
it contains no scripts or external resources. Private receipts contain exact
source pointers and document/reference metadata. Do not upload those files to
GitHub. Existing offline audit/report/reproduce commands keep their prior meaning
and original findings; resolve-pilot is the explicit superseding evidence layer.

The seven new historical reference responses are new snapshots with separate
request reservations. The original 88-attempt acquisition and its state are not
resumed or rewritten. No price/minute downloads, paid upgrade, QUSA credential
access, model, signal, portfolio or backtest occurs. Native and Docker proof plus
final CI/checkpoint identities are recorded in the PR and [STATUS](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/STATUS.md).

## Handoff after owner review

1. Review the documentary continuity policy, preserved discrepancies, passing
   checks and exact candidate ID. Owner approval/merge accepts this finite daily
   release scope; the original audit remains historical evidence.
2. Record the owner-approved policy revision and candidate ID as the release
   receipt, close #30/#41, and reconcile the foundation tracker. Preserve all
   previous artifacts and their comparisons.
3. Roadmap the next product phase in a separate discussion using the accepted
   daily dataset. Establish its objective and permitted scope before selecting
   models or implementing research/backtests. No extra minute acquisition is a
   prerequisite for that discussion.
