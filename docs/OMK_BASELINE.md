# OpenMarketKit migration baseline

The source candidate is 85b90f58b83c651ca29d5b083b0c4cda3d20da62. GitHub reported offline, dependency submission and all three CodeQL analysis jobs successful. The initial work queue is #170. No migration has run on user data.

## Release evidence

[Beta.4](https://github.com/ranasid17/openmarketkit/releases/tag/v0.1.0-beta.4) at 4f716bb3c38ac650a9a489df6e098bed9a2501d6 shipped listing discovery. Local copies of both published ZIPs matched GitHub's SHA-256 digests.

| Bundle | SHA-256 |
|---|---|
| macOS arm64 | c3f447e5daaf1ee9c23030c3fb473372ed64fc85c527d5a2be8f19bb097da957 |
| Windows x64 | 9a5b8d5ea3d65a6be6104e9bb8f1f7766d760c71791928344e464d139d31f1b7 |

#141 records Apple Silicon Docker startup, restart and persistence, with amd64 under emulation. Earlier Finder checks in #126 leave browser quarantine, live exports and offline reopen unproven for this build. #95 is not evidence of a native Windows pass. Retest the actual new packages on both hosts before claiming support. #142 landed via #143. Only UI markup, options behavior and its browser test changed since beta.4. Preserve the guided listing order and all-empty versus mixed pricing explanations.

## Rehearsal

Fetch both beta tags and install the locked dependencies. From the root run `python scripts/rehearse_upgrade.py`. Each source tree loads its own modules. Temporary synthetic data only. Five stock rows, one interrupted stock checkpoint, two option listings across a split, one bar and one empty response. The script takes a stopped backup and checks independent upgrade and rollback copies, including checkpoint resume. Compare hashes within each run because fresh IDs vary. This checks source compatibility, not the installers.

For a real recovery stop both services, preserve the original volume and back up the whole stopped workspace including journals. Restore to an isolated empty destination. Verify IDs, counts and hashes disconnected before reconnecting. If a checkpoint cannot resume, retain its original evidence and use the matching old build on a separate restored copy. Never edit manifests, run simultaneous writers or remove the original volume.

### Synthetic receipts from the baseline run

```text
v0.1.0-beta.3 {"bundle": "a20d250dc686666deeff53457619f50bb6ad2c863651beea70c8a82517c26c24", "checkpoint": "edb3fa2996274bff853ba8540795f2c4", "counts": {"option_adjustments": 1, "option_contracts": 2, "option_coverage": 2, "option_daily_bars": 1, "option_listings": 2}, "job": "a493e67c9bd5455989b28c523b68e9cd", "manifest": "049beb507171699c4258fa7a959d4f0cbbb0363309179af655ba4a8670f156f3", "parquet": "ec5ae4d1b414c7cdc0f151b64bdc1d0fb0a71cba8e8242cc382e26517eb3584c", "rows": 5, "stock": "e36c29cc37e94bb08fc158d698701a32f526a5daecb5c51dab2f1fd7032e9f9b"}
v0.1.0-beta.4 {"bundle": "e9766c76ca5c9f45793622fd4d05eeb7734a02525f90491d6a4da82047a021a5", "checkpoint": "ccfc0192fb6b421f8924792c0b6dfb7c", "counts": {"option_adjustments": 1, "option_contracts": 2, "option_coverage": 2, "option_daily_bars": 1, "option_listings": 2}, "job": "75a55fc3cb0a40fe8127b9dafc6c975b", "manifest": "599f903d5a49fdf8adb6a3bd6df9623737b894ec8e72594953f1e141ef7707b8", "parquet": "ec5ae4d1b414c7cdc0f151b64bdc1d0fb0a71cba8e8242cc382e26517eb3584c", "rows": 5, "stock": "e36c29cc37e94bb08fc158d698701a32f526a5daecb5c51dab2f1fd7032e9f9b"}
candidate {"bundle": "b23a27cba6df479f8cf6ad621d6fdf8d71c62071a706dc76ee46342d90a70f7b", "checkpoint": "e738ae4e61f64cefafcdd404d772e6ea", "counts": {"option_adjustments": 1, "option_contracts": 2, "option_coverage": 2, "option_daily_bars": 1, "option_listings": 2}, "job": "de5ec4ab31ec4b83ad62334a3807ca2b", "manifest": "8cad1620211ea67970b7b933bd0fa39cb6e941da3f8762fdf97fd7369f1d17c0", "parquet": "ec5ae4d1b414c7cdc0f151b64bdc1d0fb0a71cba8e8242cc382e26517eb3584c", "rows": 5, "stock": "e36c29cc37e94bb08fc158d698701a32f526a5daecb5c51dab2f1fd7032e9f9b"}
```

## First investigation and usability protocol

After [native acceptance](DESKTOP_RELEASE.md), open the [maintainer worksheet](BETA.html)
locally in a browser. Use a clean, isolated test environment and keep screen sharing off.
Read the consent prompt first. Keep the scoring key
private. Recruit through the maintainer and report group results on
[#168](https://github.com/ranasid17/openmarketkit/issues/168) with candidate
revision, host mix, unresolved blockers and follow-up counts. Recheck the
worksheet using `node ui/tests/beta.cjs` with the [browser tools](UI_LIMITATIONS.md).
Synthetic test entries never count as volunteer sessions.

Use fictional TEST, sessions 2025-01-02 and 2025-01-03, expiry 2025-01-17, strikes 95 and 100, both sides. Use UTF-8 CSV with underlying (text), session and expiration (ISO dates), right (call or put), strike and open/high/low/close (decimal), volume (nonnegative integer). Declare standard 100-share contracts, USD unadjusted daily trades and New York sessions. Supply dated listings and outcomes separately.

Version A has four prices on day one and only the 95 call on day two. Day two's 95 put returns empty, 100 call is denied and 100 put is interrupted. Six successful requests, five bars. Version B adds the interrupted price and revises the day-one 95 call close from 6.10 to 6.15. Expect one addition, one revision and two unpriced. Without listings and outcomes report five rows and unknown expected coverage. Never infer no trading from the file alone.

Ask five volunteers individually to describe a recent discrepancy, manual steps and minutes spent. Request a fictional reproduction only. No keys, logs or restricted files. Measure installation separately. Observe without coaching as they explain the gaps, compare versions and reopen offline. Record anonymized time, mistakes and checks replaced. Target 4/5 unaided completions, under five minutes after launch, 3/5 successfully importing their own files privately (record blocked attempts separately) and 2/5 finding a useful discrepancy or replacing a manual check. Ask about voluntary repeat use after 30 days (target 3/5). This is a protocol, not a recruitment or test result.
