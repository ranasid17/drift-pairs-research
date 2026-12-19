# U12 release review

**UAT decision accepted on December 19, 2026.** Sid reran the live NFLX download on merged main at `fab8101` after [#90](https://github.com/ranasid17/drift-quant/pull/90), confirmed the download summary and missing-date tables looked good, and explicitly reported that UAT passes.

| Live NFLX rerun | Result |
| --- | --- |
| Requested | November 19, 2023 through December 18, 2026 |
| Observed | December 19, 2024 through December 18, 2026 |
| Bars and coverage | 501 of 773 scheduled sessions, partial |
| Missing coverage | One leading gap, November 20, 2023 through December 18, 2024, with 272 missing sessions |

The saved result supplied the date and coverage counts. Owner sign-off covers the live rerun and the displayed summary and missing-date tables. Earlier Chrome checks verified keyless reopening and the saved Parquet checksum independently. Spoken screen-reader output, use on a physical phone, and Vinay's host and feedback were not confirmed in this acceptance record.

## Initial candidate and scope

The initial application tested on December 18, 2026 was [dd6eedf](https://github.com/ranasid17/drift-quant/commit/dd6eedf2030a695eaee7215bb2e84b7c75a94b55),
the merge of [U11](https://github.com/ranasid17/drift-quant/pull/67).
U12 changes documentation and review evidence only. The README is a
Docker build input, so a rebuild can produce a different image ID. Record
the actual revision and image used for the live run.

| Item | Observed locally |
| --- | --- |
| Host | Apple silicon Mac, Chrome, Docker Desktop, Linux arm64 engine 29.10.1, Compose 5.8.1 |
| Regular web image ID | `sha256:01c53a14b34376a686cecd69f69b8611dfcd12b210be145d6c054c3e2e6402bd` |
| Slow fixture image ID | `sha256:6c395b1598d533ae93cd5c5b0c0c387dd887d4472a8a5cd7861c7115818593e1` |
| UI regression | 88 passed with Python 3.15.2 using `python -m unittest discover -s ui/tests -v` |
| Automated checks | See the checks on the [U12 review linked from #55](https://github.com/ranasid17/drift-quant/issues/55) for the documentation revision |

## Checks performed

- [x] Started the regular service on loopback with a clean volume. Chrome
  showed the disconnected form without a fixture banner. A foreign Origin
  returned 403. No live key was entered.
- [x] Used the [demo commands](U12_DEMO.md) with a separate disposable
  fixture project named `drift-u12-demo`. Checked rejected and denied keys,
  empty NVDA weekend coverage and SPY cancellation during the rate wait.
- [x] Stopped after one NVDA page, recreated the container, reconnected and
  explicitly resumed. The January 2–31, 2025 result had 20 unique dates
  across two pages. After another recreation, Chrome reopened all 20 rows
  and exported Parquet while disconnected.
- [x] Export and stored Parquet matched SHA-256
  `8cfc835a6f516287f5f238d303e477a923a1edccdad18f5b3069fee0db1bcb67`.
  The three synthetic keys were absent from all 18 fixture volume files.
  The before/after hashes matched for eight existing download files and
  13 files in the accepted pilot normalization directory.
- [x] Captured [startup](../ui/screenshots/u12-startup.png),
  [interruption](../ui/screenshots/u12-interrupted.png) and
  [offline reopening](../ui/screenshots/u12-reopened.png).

## Live AMD receipt · December 18, 2026

Sid reported successful connection, ticker validation and cancellation.
Verified the three saved Docker artifacts against their sanitized provider
pages. The review container image was
`sha256:6f730bdfacd05d0c08bb96b9043669d488f5ea951dd29c0af53a1e5e9e62e898`.
The source commit for that image was not independently confirmed.

| Requested dates | Observed dates | Rows / expected sessions | Coverage |
| --- | --- | --- | --- |
| 2025-01-04 through 2025-01-05 | None | 0 / 0 | Empty weekend |
| 2026-01-04 through 2026-12-18 | 2026-01-05 through 2026-12-17 | 241 / 242 | Partial, December 18 missing |
| 2024-01-04 through 2026-12-18 | 2024-12-18 through 2026-12-17 | 501 / 743 | Partial, 241 leading sessions and one trailing session missing |

Each response had one page and no continuation link. The longest result
contained 501 unique dates and no interior gaps. Its first bar matches
[Massive's rolling two-year history window](https://massive.com/knowledge-base/article/how-much-historical-stock-data-does-massive-have)
for Stocks Basic. The plan was not independently verified. Both nonempty
requests completed around 7:46–7:47 p.m. ET, before
[Massive's documented 8:15 p.m. ET end-of-day availability](https://massive.com/knowledge-base/article/on-the-free-basic-plan-when-can-i-pull-the-previous-trading-days-data)
on Stocks Basic. The likely causes and the dense list of dates are tracked
in [coverage display follow-up #69](https://github.com/ranasid17/drift-quant/issues/69).

## Coverage display findings

The long AMD request put 242 missing dates into one paragraph. It was hard
to see the two edge gaps or tell whether any date was missing within the
returned span. The result also gave no guidance about a likely history
cutoff or a same-day bar still awaiting publication. The weekend result
was correct but would be clearer if it explicitly said there were zero
scheduled sessions.

[Issue #69](https://github.com/ranasid17/drift-quant/issues/69) tracks the
coverage timeline, grouped date ranges and provider context. The fix merged in
[#70](https://github.com/ranasid17/drift-quant/pull/70). The later coverage table
changes merged in [#90](https://github.com/ranasid17/drift-quant/pull/90), and
Sid accepted the updated build after the NFLX rerun.

## Sid review

- [x] Connect with a personal key, validate a non-pilot ticker and download live AMD bars.
- [ ] Confirm the live app revision, review the chart and table, export Parquet
  and reopen the saved result after restart while disconnected.
- [ ] Complete step 8 with the labeled fixture, including cancellation and resume.
- [ ] Confirm the candidate checks passed and review [known limits](UI_LIMITATIONS.md).
- [x] Record the owner decision and applicable limitations. Sid accepted the NFLX retest described above.

The [U09 review](https://github.com/ranasid17/drift-quant/pull/65) records an
earlier live NVDA result. Local verification reopened that 21-row artifact.
The AMD findings above record the initial U12 live result. Leave credentials,
private paths and raw files out of the review.

Record this information on [#55](https://github.com/ranasid17/drift-quant/issues/55)
or its draft PR. Obtain the regular image ID after launch with
`docker image inspect drift-u12-review-web --format '{{.Id}}'`.

```text
Reviewer, date, commit, image ID and host
Live ticker, requested and observed dates, pages, rows, coverage and gaps
Chart/table comparison, export hash, disconnected reopen and key prompt
Fixture outcomes and any help required
Decision, limitations, required fixes and retest results
Vinay feedback if received
```

The [foundation tracker](https://github.com/ranasid17/drift-quant/issues/1)
is closed for the accepted daily pilot. U01–U11 are closed under the
[UI milestone](https://github.com/ranasid17/drift-quant/milestone/2).
The merge of [#68](https://github.com/ranasid17/drift-quant/pull/68) records
the owner acceptance and closes [U12](https://github.com/ranasid17/drift-quant/issues/55).
