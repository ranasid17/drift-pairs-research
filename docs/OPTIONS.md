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
