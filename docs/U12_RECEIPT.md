# U12 release review · December 18, 2026

**Decision pending.** Sid has not yet performed the [eight-step demo](U12_DEMO.md).
The live receipt and explicit owner decision remain open. No release has
been published. Vinay's feedback has not been recorded.

## Candidate and scope

The tested application is [dd6eedf](https://github.com/ranasid17/drift-quant/commit/dd6eedf2030a695eaee7215bb2e84b7c75a94b55),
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

## Sid review

- [ ] Complete steps 1–7 on the candidate with a personal key and a non-pilot ticker.
- [ ] Complete step 8 with the labeled fixture, including cancellation and resume.
- [ ] Confirm the candidate checks passed and review [known limits](UI_LIMITATIONS.md).
- [ ] Record **accepted** or **changes requested** and the applicable limitations.

The [U09 review](https://github.com/ranasid17/drift-quant/pull/65) records an
earlier live NVDA result. Local verification reopened that 21-row artifact.
It predates changes to the service, job handling and packaging. A fresh
candidate download is required. Leave credentials, private paths and raw
files out of the review.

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
[U12](https://github.com/ranasid17/drift-quant/issues/55) and the
[demo epic](https://github.com/ranasid17/drift-quant/issues/43) remain open
for human acceptance.
