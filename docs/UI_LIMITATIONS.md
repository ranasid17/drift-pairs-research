# Download UI limitations

- **Scope.** One local user and one active job per workspace. Choose up to 20
  active US-listed USD common stocks or ETFs, daily frequency, up to five
  calendar years per request. A lookup today cannot establish historical
  listing continuity or entitlement. Coverage depends on the subscription.
- **Options.** Review one underlying across up to 64 session and expiration
  pairs within a 92-day span. The preview allows up to 48 contracts and
  480 contract days. An empty listing can reflect the expiration or strike
  selection. Narrow a large request by choosing one side, fewer dates or a
  smaller strike range. Option bars are unadjusted. See the [options guide](OPTIONS.md).
- **Stock prices.** Choose raw or split-adjusted vendor daily bars. Raw prices can jump
  at splits. There is no dividend adjustment, total return, pair alignment or
  research-readiness assessment. The separate [pilot decision](https://github.com/ranasid17/openmarketkit/issues/1)
  applies only to its reviewed XOM/XLE data. Minute coverage remains incomplete.
- **Coverage.** Completed means the download was saved. A successful request
  can return partial or empty data. Missing sessions may have had no trades.
  Inspect the missing ranges before using the file. The chart shows the full
  saved range, and the OHLCV table scrolls.
- **Connection.** The key stays in server memory for the session. Disconnect,
  30 minutes of inactivity or shutdown clears it. A request already in flight
  may finish first. Cancellation is unavailable during final publication.
  Restarted work waits for explicit resume. If verification fails, review
  a fresh request. Changing a form field leaves the old request intact.
- **Storage.** The local Docker volume contains private source pages and
  results. Keep the same project and volume. Removing the volume loses
  that workspace. Export files separately. Browsing saved results requires
  neither a key nor a provider call.
- **Evidence.** The offline fixture cannot prove a live download. Browser testing covers Apple silicon
  with Chrome. Spoken screen-reader output and a physical-phone retest
  have not been confirmed.
  Vinay's host and feedback remain unconfirmed. See the [receipt](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/U12_RECEIPT.md).
