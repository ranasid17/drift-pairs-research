# D2 bounded subscription feasibility

`doctor` assesses XOM/XLE identities, endpoint access, observed history and
session-method candidates using only the current runtime credential. It never
purchases access, switches providers or downloads a continuous bulk history.
Public documentation is an API contract, never proof of account entitlement.

## Install and run

Activate the existing Drift Conda environment, then install the updated lock
and project. The lock adds exchange-calendars 4.13.3 and pinned transitive
calendar dependencies, including numpy/pandas/tzdata. These serve calendar
resolution, not statistical modeling. Both arm64 macOS and Linux are tested by
the normal native/CI paths; other platforms remain unverified.

```sh
python -m pip install --only-binary=:all: --require-hashes -r requirements.lock
PIP_NO_INDEX=1 python -m pip install --no-deps --no-build-isolation .
python scripts/check_offline.py
drift-data doctor --help
```

Live commands require explicit opt-in and a key already set as
`POLYGON_API_KEY` in the environment, or a user-selected credentials file.
Never put a key on the command line; no dotenv/QUSA discovery occurs.

```sh
drift-data doctor --online --config configs/data_v1.toml
# Continue a saved probe using the ID printed by the command:
drift-data doctor --online --config configs/data_v1.toml --resume PROBE_ID
```

`--max-attempts` accepts 1..80 per invocation, counting all HTTP dispatch
reservations including retries and pagination. A reservation is fsynced before
dispatch; process interruption may conservatively overcount a call never sent.
`--deadline-seconds` accepts 1..3600 (default 1200). There is one shared worker
at five requests/minute. A root-wide invocation lock prevents two doctors using
the same data root from dispatching concurrently; independently configured roots
still require the operator to respect the account-wide quota. A persisted UTC
dispatch reservation restores the initial wait across continuations. No automatic second invocation is started at the cap.
`--as-of` optionally freezes an aware ISO instant no later than invocation time.
An explicit `--host api.massive.com` selects the alternate approved provider
host; the default remains api.polygon.io. There is no redirect forwarding or
automatic host fallback. `--legacy-actions` probes deprecated v3 action routes
separately; use that flag again when resuming such a probe.

## Frozen request plan

The pinned XNYS calendar resolves the latest fully completed session on a date before the captured as-of date in
America/New_York, without weekday arithmetic. Provider delivery/finality
is verified separately and is not assumed merely because the exchange closed.
The full schedule, library versions and UTC instants are saved. The current
XNYS schedule is the diagnostic core-session candidate for verified XNYS XOM
and ARCX XLE identities; [NYSE's current hours/calendar](https://www.nyse.com/trade/hours-calendars)
supports matching core hours and stated holiday/early-close schedules. This
does not certify historical venue continuity; D5 freezes full normalized sessions.

The initial plan probes both identities and single-session day/summary/minute
samples at recent, approximately 2/5/10/20-year dates, plus 90-day split/dividend
windows around each sample. It includes separate documented-price-floor and
bounded documented-action-floor samples. Current action routes are preferred;
there is no recurring-only filter. Additional ordinary, DST-before/after and
early-close samples use the frozen schedule, with duplicate queries removed.

Prices explicitly use adjusted=false. Minute requests span scheduled open
through scheduled close minus one millisecond; returned timestamps are checked
against [open,close), and the first and final scheduled minute must be present
for boundary validity. Missing interior minutes remain visible and do not prove
transport loss. Equal summary/minute prices are only diagnostics, not proof of
summary field semantics; disagreements are retained as source-definition diagnostics; they do not
invalidate the independently specified minute proxy. No exact print/auction
time or historical next-open availability is invented.

Boundary refinement bisects trading sessions only between a nonempty successful
query and a strictly older explicit NOT_ENTITLED query, using the same endpoint
and ticker. An unknown 403, empty price interval or empty sparse action response
does not create that bracket. Results retain observed min/max separately from
an entitlement boundary. Adjacent tested sessions are point evidence, not proof
that every intervening historical interval is complete.

## Evidence and continuation

All provider calls go through D3's Store.acquire_partition, journaling sanitized
pages before requesting another. Each task gets a distinct acquisition; complete
chains are verified and published, failed chains remain incomplete. The doctor
state persists the active snapshot before dispatch. An interrupted task restarts
from page one; previous journals remain linked by interrupted snapshot IDs.
Already-recorded completed queries are not fetched again. Ctrl-C records an
interrupted state and continuation; a ledger write failure stops dispatch rather
than being retried as a network error. Resume rehashes saved
successful evidence and the frozen calendar, and requires the same implementation,
calendar dependency versions, host, legacy flag and as-of configuration.

The data root contains probes/PROBE_ID/state.json and calendar.json plus raw D3
evidence. The report root contains probes/PROBE_ID/{DATA_FEASIBILITY.md,
capabilities.json,endpoint_contracts.json}. These runtime directories are ignored
by Git. Reports preserve safe request IDs, schema-validated capability rows and
source snapshot/page/JSON pointers; they contain no key or credential-file path.
Only typed failure categories/status/body hashes are retained for failure bodies.
No raw response, secret, or subscription-specific report is published to GitHub.

Completed attempts include ok, delayed, empty_no_events,
empty_before_reported_listing, empty_closed_session_interval, empty_unexplained,
response_values_unverified and observations_outside_request. Transport failures
remain distinct, including authentication_failed, access_denied_unknown,
entitlement_denied, endpoint_unavailable and invalid_response. Current reference
identity does not prove aliases across a name/security transition.

Report `status=complete` means the planned probe queue (including possible
refinement) finished. It does not mean every endpoint is available or the data
foundation is ready: foundation_ready always remains false here. Sparse-action
boundaries and other unresolved observations remain explicit. `candidate_verified`
means only that the sampled minute proxy met diagnostics and identities; full
ingestion, corporate actions, quality gates and dataset publication remain later.

CLI exit 0: queue complete and minute candidate verified; 3: credentials/auth
unavailable; 4: continuation required for budget/deadline; 5: queue complete but
method blocked; 2: invalid configuration/state or local storage failure. Only
allowlisted summaries are printed. Later normalization/reporting commands remain
offline by design.

## Public contract references

- [Ticker identity](https://massive.com/docs/rest/stocks/tickers/ticker-overview)
- [Custom bars](https://massive.com/docs/rest/stocks/aggregates/custom-bars)
- [Daily summary](https://massive.com/docs/rest/stocks/aggregates/daily-ticker-summary)
- [Minute session separation](https://massive.com/knowledge-base/article/does-massive-offer-pre-market-and-after-hours-data)
- [Current dividends](https://massive.com/docs/rest/stocks/corporate-actions/dividends)
- [Current splits](https://massive.com/docs/rest/stocks/corporate-actions/splits)
- [Original versus split-adjusted cash](https://massive.com/knowledge-base/article/does-massive-adjust-historic-dividends-for-splits)

Reviewed 2026-11-27. Endpoint contracts are versioned as polygon-probes-v1;
documentation statements about plan allowances are never treated as observed
account entitlements. Reports are diagnostic JSON/Markdown, not the later D9
HTML data-quality report.


## D2 method decision — 28 November 2026

`regular-session-method-v2` selects only the unadjusted scheduled-boundary
minute proxy when both identities and ordinary, DST-before/after and early-close
samples pass. It requires successful complete page chains, valid prices and
unique grid-aligned timestamps inside `[open,close)`, including the opening and
final scheduled minute. Interior gaps are counted and retained; they do not
invent prices. D5/D8 apply full economic and continuous-coverage validation.

The open is the opening-minute bar's open and the close is the final scheduled
minute's close. Exact execution timestamps, official auction prices, promised
fills and historical causal availability remain unverified. This is the fallback
already permitted by section 4 of the reviewed foundation plan. The daily summary
remains a separate vendor source. Its price differences are recorded with signed
deltas and evidence pointers; equality is not a prerequisite for this minute
method. Missing/invalid boundaries or an incompatible source still block it.

The [custom-bars contract](https://massive.com/docs/rest/stocks/aggregates/custom-bars)
defines timestamps as interval starts and aggregates from qualifying trades.
The [daily summary](https://massive.com/docs/rest/stocks/aggregates/daily-ticker-summary)
does not independently establish exact auction/print semantics. Therefore the
observed discrepancies do not identify the specific trades that caused them.
No wider post-close minute is added to force equality.

### Availability policy

New probes use `prior_eastern_calendar_day_v1`: exclude the current New York
calendar date even after its exchange close, then choose the most recent completed
session. Provider success is separately recorded as `resolved_provider_available_end`
per symbol for minute boundaries. A denial remains typed evidence, not a promise
that yesterday's data must be delivered. A successful `DELAYED` response is kept
as such; it does not mean historical bars are missing. No assertion of finality
or an unrevised historical vintage follows from success.

Public docs conflict: the [13 November 2026 changelog](https://massive.com/changelog)
states end-of-day stocks/options release at 20:15 ET, including early closes;
the [Basic FAQ](https://massive.com/knowledge-base/article/on-the-free-basic-plan-when-can-i-pull-the-previous-trading-days-data)
still states after midnight ET. Reviewed 28 November. The conservative next-day
policy avoids dependence on an unverified evening release time. It does not
infer this account's tier. The original same-day denial occurred shortly after
the early close, before either documented release time; next-day success does
not resolve which evening release rule applied.

### Offline evidence reassessment

```sh
drift-data review-probes --config configs/data_v1.toml \
  --probe 68b05398333f4080a6982aaf35f10a8c \
  --probe 2ab818ee0c2548789712f06636207176
```

One to eight explicit probe IDs may be selected. No credentials are loaded and
no network is dispatched. State/calendar hashes, endpoint/schema/host/schedule
compatibility, acquisition-to-task bindings, page integrity, response envelopes
and source references are checked before reassessment. Identity conflicts and
ambiguous simultaneous observations are rejected. Failures must match durable
failed acquisitions. Successful prices/diagnostics are recalculated from raw
snapshots, not copied from old derived state.

Original states, as-of instants and implementation fingerprints remain unchanged.
Different implementation fingerprints are allowed only as historical provenance:
current code reinterprets their compatible raw endpoint evidence. This does not
prove original source authenticity; the implementation-source audit is documented
separately in [D2 ACCEPTANCE REVIEW](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/D2_ACCEPTANCE_REVIEW.md). Conflicting frozen schedules, endpoint
versions, hosts or instrument identifiers are rejected.

The newest captured as-of wins for the same ticker/endpoint/requested interval;
all prior capability outcomes remain in the assessment. A partial follow-up can
supply its completed checks without asserting its entire queue completed. The
assessment's as-of is later evidence, not information available to the first run.

Reports are under `reports_root/assessments/ASSESSMENT_ID/`: DATA_FEASIBILITY.md,
capabilities.json and endpoint_contracts.json. The deterministic assessment ID
includes source-state hashes and the reviewing implementation fingerprint.
Changed inputs/code produce a different assessment. Exit 0 means the diagnostic
minute candidate passed; 5 means blocked; 2 means invalid/incompatible/corrupt
evidence. `foundation_ready` remains false. Original probe continuation rules
still require the original code/dependencies and never resume automatically.
