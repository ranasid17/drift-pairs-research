# Historical option discovery

Use the installed Drift CLI and the same runtime POLYGON_API_KEY as the
foundation downloader. Each online command creates a fresh, private snapshot
under the configured data root. The options adapter contacts api.massive.com
and shares the foundation dispatch ledger and invocation lock. It allows up
to ten pages with two attempts per page and a five-minute transport deadline.

For one historical session and expiration, request the chain that was active
as of that session. Both calls and puts are included.

```sh
drift-data options --config configs/data_v1.toml --underlying XLE --session 2025-12-04 --expiry 2025-12-19 --online
```

Use the returned snapshot ID with the original selection to verify the
stored evidence offline. Add --show-listings to print the two normalized
tables to a private terminal.

```sh
drift-data options --config configs/data_v1.toml --underlying XLE --session 2025-12-04 --expiry 2025-12-19 --snapshot SNAPSHOT_ID --show-listings
```

To check independent daily bar access, supply one option ticker from the
listings. The query requests a single unadjusted day. Use the same contract
argument with --snapshot for offline inspection.

```sh
drift-data options --config configs/data_v1.toml --underlying XLE --session 2025-12-04 --expiry 2025-12-19 --contract O:XLE251219C00090000 --online
```

A successful request returns observed or empty. Only observed confirms
a returned record for that specific request. A denial, failed request,
invalid terms or incomplete chain exits nonzero. Failed attempts can have a
snapshot ID for diagnosis. Offline inspection requires a published snapshot.

The supported roots are XOM and XLE with an optional numeric adjustment
suffix. Other roots need separate review. Discovery uses historical as_of
with expired=false. The same expiry can appear on its expiration date and
return an empty active chain on the following session. Each query reflects
the provider's historical response at retrieval time.

The v1 definitions in option_tables.py scope keys to one snapshot. Drift
rebuilds contract terms and dated listings from verified stored pages.
A source reference identifies the partition, one-based page and JSON pointer.
Contract IDs hash the terms including provider ticker, correction and
deliverables. Cross-split mappings require separate adjustment evidence.
Daily bars, coverage and adjustments have row contracts for subsequent
acquisition and audit work. This command only probes a single bar.

Provider documentation covers [historical listings](https://massive.com/docs/rest/options/contracts/all-contracts)
and [daily aggregates](https://massive.com/docs/rest/options/aggregates/custom-bars).

## Daily downloads and audit

The O04–O07 workflow uses the CLI and the same configured private storage
root throughout. A plan covers the supplied chain snapshots only. Supply one
snapshot per underlying, session and expiry of interest. Include both sides
of an adjustment. Each command below uses the IDs printed by earlier steps.

1. **O04, preview.** Verify the chain evidence and select listed contract days.
   Review the returned tasks and estimates before starting a job.
2. **O05, download.** Start a fresh job, then run it in bounded batches.
   Save each completed request independently so interrupted work can resume.
3. **O06, reconcile.** Check XLE terms across the December 2025 split using
   the full source and destination chains, including strikes outside the filter.
4. **O07, audit.** Replay the verified evidence offline, inspect the independent
   verdicts and compare the audit hash across repeated runs.

For example, use the December 4 and 5 chains for the December 19 XLE expiry.

```sh
drift-data options-plan --config configs/data_v1.toml --chain BEFORE_ID --chain AFTER_ID \
  --right call --expiry-min 2025-12-19 --expiry-max 2025-12-19 \
  --ticker O:XLE251219C00090000 --ticker O:XLE251219C00045000
drift-data options-start --config configs/data_v1.toml --plan PLAN_ID
drift-data options-run --config configs/data_v1.toml --job JOB_ID --online --limit 1
drift-data options-run --config configs/data_v1.toml --job JOB_ID --online
drift-data options-audit --config configs/data_v1.toml --job JOB_ID
```

Use --right call, put or both. Optional --strike-min and --strike-max apply
to the reported strikes on each date. Expiry and strike bounds are inclusive.
A ticker may exist on both dates with different economic history. Each matching
listing contributes one task. The preview caps inputs at 64 chains, 48 unique
tickers and 480 contract days. The storage estimate uses a planning allowance
of 32 KiB per task. Actual filesystem use depends on page and journal sizes.

The run limit counts tasks (default 20), each with at most two HTTP attempts.
The first failed request stops the batch. Repeat options-run with the job ID to
retry unfinished work after correcting the cause. Ctrl-C preserves completed
checkpoints. To terminate a job use options-cancel --config configs/data_v1.toml
--job JOB_ID. An in-flight request can finish and leave private evidence.
Starting a new job refreshes all selected data. Add --reuse PRIOR_JOB_ID to
options-start for incremental downloads. Reuse requires identical task details,
including the dated chain snapshot, and verified stored pages.

The audit returns daily bars, coverage and adjustment links. A complete empty
response can satisfy coverage while pricing remains partial. Incomplete and
denied requests block coverage. Pass --acquisition ID to options-audit to check
session availability against a verified foundation daily acquisition. Omission
leaves alignment unverified. Keep audit output private.

The adjustment check covers standard XLE contracts crossing December 5, 2025.
[OCC memo 57734](https://infomemo.theocc.com/infomemos?number=57734) supplies
the two-for-one count, halved strike with cent rounding, premium multiplier of
100 and 100-share deliverable. The check compares expiration, right, strike,
exercise style and reported shares. Ambiguous mappings and unsupported terms
block adjustment readiness. XOM is independent. The audit covers selected
listings and the documented event only. Full release validation is O12.

## Web workspace roadmap and acceptance

O08–O10 share one end-to-end path through New download and Saved data.

1. **O08 · Review and download.** Connect to Massive, choose Options in
   New download and select XOM or XLE. Enter a historical date range, one
   or two exact expirations, contract type and optional strike bounds.
   Review options retrieves the dated listings. Change the strike or side
   filters to reuse those listings in the same session. Confirm the daily
   request estimate, then pause, resume or cancel at a request boundary.
   The browser advances the job one contract day per request. Closing the
   page stops further steps. Reconnect and resume from Saved data.
2. **O09 · Verify independent histories.** Open Saved data and search
   by underlying. Each confirmed options request has its own progress,
   observed bar count, pricing coverage and last update. Open a saved
   result after disconnecting. Find underlying history searches the stock
   catalog for the same symbol. This link alone establishes no price
   alignment. Existing stock and ETF data retain their original IDs.
3. **O10 · Inspect the chain.** Choose a session and expiration. Select
   a call or put by strike to read contract terms, daily closes, volume
   and missing observations. History is scoped to the selected contract
   terms within the saved job. A split can lead to a different contract ID.

For a synthetic browser check, run the fixture service described in
[the UI guide](../ui/README.md) and connect with demo-connect. Choose XLE,
December 2–3, 2025, expirations December 5 and 19 and both strike bounds
at 90. Expect four contracts and eight contract days. The fixture omits
the December 3 put bars. Verify the missing prices after reopening offline.
The automated version uses Chrome and playwright-core with
`node ui/tests/options.cjs` and the installed Drift interpreter in PYTHON.
