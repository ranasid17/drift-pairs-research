# Historical option discovery

In the development build, choose **Options**, enter a ticker and completed
dates, then select **Find listings**. The published beta.3 uses manual dates.
Drift reads up to ten pages per session. Stop after a session and resume
in the same connected form. Changing ticker or dates starts a new search.
A failed page leaves that session incomplete. Retry before reviewing.

Pick one or two expirations. The session counts show when the provider
listed each expiration. An expiration can appear midway through the range.
Choose calls, puts or both and optional inclusive strike bounds. The counts
update locally using the saved listings. A session contributes one pair
per chosen expiration that has not yet passed, even before its first listing.
Stay within 64 pairs, 48 distinct tickers and 480 listed contract days.

For a small example, find XOM on December 18, 2026. Choose January 15, 2027
if available and set both strikes to $120. Review the two contract tickers
before confirming. A listing does not guarantee a daily bar. Open the saved
chain to check missing bars and export the Parquet ZIP. Actual listings
and pricing access depend on the subscription.

Provider contract filters are documented in [Massive's contract reference](https://massive.com/docs/rest/options/contracts/all-contracts).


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

## O11 · Export and recover offline

Open a completed job in Saved data and choose **Export Parquet ZIP**. Drift
rechecks the stored pages and coverage, assembles the ZIP in memory and
reads it back before sending it. Interrupted downloads can be retried from
the same saved job. Resume incomplete jobs first. An empty but successful
provider response can be exported with its coverage record.

Move the ZIP to another directory or machine with Drift installed. Verify it
without a key or the source workspace using the installed command below.

```sh
drift-data options-verify --bundle /path/to/drift-options-JOB_ID.zip
```

Exit zero reports the job, manifest hash and table sizes. Preserve the
original manifest hash to compare copies. A failed integrity check exits
nonzero. Download another copy from the verified workspace if necessary.
The archive holds the normalized data. Keep the original workspace for
resuming acquisition, raw page replay and browsing in Saved data.

| Member | Contents |
| --- | --- |
| contracts.parquet | Terms per discovery snapshot and contract ID, including any linked split destination outside the bar filter |
| listings.parquet | Session and ticker for each included contract observation |
| daily_bars.parquet | Observed unadjusted OHLCV, vendor timestamp, optional VWAP and trade count |
| coverage.parquet | One outcome per planned session and ticker, including empty responses |
| adjustments.parquet | Reviewed before and after contract references, effective date, strike and contract factors, multiplier and deliverable |
| manifest.json | Format version, job, selection, source snapshot IDs, audit verdicts, file hashes and counts |

Dates use Arrow date32, prices and strikes use decimal128(28,12), and counts
and millisecond timestamps use int64. Additional deliverables use JSON text.
The original strike and share strings preserve contract identity across
decimal conversions. Join each task in the manifest to its contract using
chain snapshot ID and contract ID. Join coverage by session and ticker.
Observed coverage supplies the daily snapshot ID for the matching bar.
A listing and a daily bar come from separate provider snapshots.

## O12 · Release acceptance roadmap

1. Use a fresh private workspace. Download raw XOM and XLE daily history for
   December 1–12, 2025. Discover both December 5 and 19 expiries on each
   session through expiry. Request the December 5 active chain again on
   December 8 with the single-session CLI to verify expiration.
2. Select up to 48 distinct tickers, covering calls and puts on both names
   and expiries. Use the December 19 XLE 90 and 45 strikes on December 4–5
   for the split. The CLI plan accepts repeated --ticker arguments for this
   discontinuous selection. Stop after one completed request, reopen and
   resume the same job. Check that its first snapshot is reused.
3. Reopen completed jobs offline, export twice, compare the bytes and
   verify the moved copies. Confirm a missing bar stays missing. Run the
   offline foundation suite, UI suite and the browser check above.
4. Run the offline check from the repository root with the installed
   package. Repeat --stock for the two underlying dataset IDs, --chain
   for all 32 snapshot IDs including the two expiry checks, and --job for
   each sampled options job. Use the service workspace as the data root.

```sh
python -m scripts.verify_options_release --workspace PRIVATE_ROOT \
  --stock XOM_ID --stock XLE_ID --chain SNAPSHOT_ID --job JOB_ID
```

The checker verifies the selected evidence and reports an evidence ID.
Fresh acquisition, interruption and browser behavior require separate
run evidence. Only the owner can record release acceptance. Keep private
paths, downloaded files, credentials and provider responses out of GitHub.

## Offline CSV preview for developers

The Python preview reads a [prices CSV](examples/option-prices.csv) and an optional
[dated listings CSV](examples/option-listings.csv). Both examples are synthetic.
In this example TEST has one call price and two listings. The put has no price in
the file. Whether anyone requested that price is unknown. Prices alone give no
expected count. Neither example saves a dataset or contacts a provider.

Run from the repository root with the development package installed.

```python
from pathlib import Path
from drift_data.option_csv import preview

folder = Path("docs/examples")
result = preview(
    (folder / "option-prices.csv").read_bytes(),
    listings=(folder / "option-listings.csv").read_bytes(),
    session_rule="America/New_York",
    price_basis="raw",
)
print(result.price_count, result.listing_count, result.rejected)
```

Use UTF-8 with a header and comma separators. Dates use YYYY-MM-DD. Use uppercase
symbols and lowercase call or put. Supply unadjusted daily trade prices in USD
per share and volume in contracts. Strike and OHLC have up to 16 integer and
12 fractional digits. Use a decimal point. Volume is a nonnegative integer.
The preview checks formatting. Session validity, OHLC consistency and deliverable
checks belong to Data Health. The two files do not establish contract multipliers.

The first five price columns identify a contract on one date. Repeated valid keys
within one file exclude every copy. Rejections point to the starting line, counting
the header as line 1. Additional columns with simple identifier names are reported
and ignored. A broken header, malformed quoting or invalid encoding stops preview.

Both files together can contain up to 12 MiB and 100,000 data records. Each record
including line endings can contain up to 16,384 decoded characters. Each header
can have up to 64 columns. The parser checks cancellation and a five-second
deadline between lines. The first limit reached applies. Callers must bound
input before reading bytes. In the browser, confirmation expires after ten minutes.
Drift v1 ZIPs are limited to 64 MiB, five Parquet members and the manifest.
The verifier runs for up to 15 seconds.

### Local CSV benchmark

On a 16 GiB MacBook Pro (MacBookPro18,3, M1 Pro, macOS 15.7.3, Python
3.15.2), all three runs at each size finished within the 60 second and
2 GB additional memory targets. Times start at preview and include confirmation,
SQLite storage, verified reopening, Data Health and JSON response decoding.

| Prices | CSV bytes | Median seconds | Range in seconds | Largest peak RSS increase | Largest process peak |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 610,070 | 0.55 | 0.55–0.56 | 52.3 MB | 175.8 MB |
| 100,000 | 6,100,070 | 5.95 | 5.94–6.10 | 507.0 MB | 631.9 MB |

Each run uses one fresh Python process and an empty temporary library. The
increase is the change in the process RSS high-water mark from before fixture
generation through the last response, in decimal MB. The timer excludes fixture
generation, browser rendering, network transfer and human review. The fixture
has five sessions, 100 strikes, calls and puts per symbol, and no listings file.
Expected coverage therefore stays unknown. Performance can vary with row width,
invalid inputs and hardware. Prices and listings share both CSV limits. Online
discovery and download request budgets are separate.

Run from the repository root with the locked dependencies and UI dependencies
installed, on macOS or Linux. Repeat each invocation in a new process.

```sh
PYTHONPATH=.:src python scripts/benchmark_option_import.py 10000
PYTHONPATH=.:src python scripts/benchmark_option_import.py 100000
```

For the Chrome walkthrough with playwright-core installed, use a new temporary
directory for the synthetic file. The test checks rejection at 100,001 rows,
then saves 100,000 rows and filters and pages through Data Health.

```sh
sample_dir=$(mktemp -d)
PYTHONPATH=.:src python -c 'from scripts.benchmark_option_import import fixture; import sys; sys.stdout.buffer.write(fixture(100000))' > "$sample_dir/prices.csv"
LARGE_IMPORT="$sample_dir/prices.csv" node ui/tests/imports.cjs
```

### Synthetic selection evidence

The built-in example includes a version 1 JSON record with a synthetic label and an
optional selected map. Keys are the five listing columns joined by commas. Each value
is observed, no_bar_returned, not_entitled or interrupted. Every selected key must
match a dated listing, with a price exactly when observed. Prices alone omit the map.

## Compare saved daily options

Open **Saved data → Compare daily options**, select a baseline and candidate, then
choose **Check overlap**. Inspect shared scope and filter differences before
opening the results. The synthetic A and B revisions declare the same fictional
100-share American contracts. They have eight shared contract-days, one added
bar, one revised close (6.10 to 6.15 USD) and two days still without a price.

Open a finding to see the original OHLC values, volume, listing evidence,
request outcome and source on each side. Exact comparisons use daily raw trades
and New York sessions. Only verified standard contracts with compatible terms
and adjustment evidence qualify. The CSV templates lack deliverable and
multiplier information, so ordinary CSV comparisons show unresolved terms.
Use verified Drift ZIPs or saved jobs for comparisons with contract evidence.
A blocked or missing adjustment audit on either job or ZIP withholds all
overlapping prices for the pair. Check Data Health for the original findings.
A row outside the overlap says nothing about removal of a price. A missing
listing reference means the evidence is unknown.

## Export a comparison

After inspecting a comparison, open **Export comparison** and review the
contents. Each download is local. Display filters and pagination do not limit
the export.

- **Private HTML** opens offline and includes a printable table, input IDs,
  conventions, price and volume values, request evidence and source references.
- **Private JSON** contains the complete comparison for local analysis.
- **Save recipe** records ordered input roles, SHA-256 hashes for files,
  selections and results, exact matching rules, schema and calendar version.
  The fingerprints can identify a matching dataset. Only share them if permitted.
- **Private data** travels separately. For completed jobs save the indicated
  Parquet ZIPs. For imports keep the original files byte for byte, including
  any listings. Recreate the synthetic inputs from Import. Finish incomplete
  jobs before exporting their ZIPs or a recipe.

If the saved comparison changes before export, check overlap again. Share any
underlying data only when permitted by its license.

## Replay a recipe offline

1. In a clean workspace, import each original input, including any companion
   listings. For a downloaded job use its original Parquet ZIP. For the
   example, choose **Import → Try synthetic example** on the second machine.
2. Open **Saved data → Compare daily options**. Select the same baseline and
   candidate in the original order. If a job and its own ZIP became one saved
   dataset, select it for both roles. Open **Replay a recipe**, choose the JSON
   recipe and select **Verify and replay**.
3. Open **Inspect differences** after verification. A/B should show one added
   bar, one revision and two unpriced days. Verification covers the complete
   comparison, independent of which rows are visible.

The recipe pins file bytes, selection, comparison and schema versions, calendar
package, conventions and exact tolerance. Local import times, workspace IDs
and display precision are excluded from result matching. A changed input,
including a refreshed download, needs a new comparison and recipe. Keep both
revisions for investigation. For version mismatches use the original release
and its locked dependencies. Verification establishes agreement with the
provided recipe. Obtain the recipe from a trusted source.
