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

## Workspace review for the v0.2.0 beta

Compare the [component examples](WORKSPACE.html) with the running fixture.
From the repository root, use the project Python environment, Node and Chrome.
Keep local screenshots and print samples outside the repository.

```sh
tools=$(mktemp -d)
npm install --prefix "$tools" playwright-core@1.66.1 axe-core@4.14.1
export NODE_PATH="$tools/node_modules" PYTHONPATH=src
node ui/tests/accessibility.cjs
SCREENSHOTS="$tools/captures" node ui/tests/visual.cjs
```

Chrome 159 on Apple Silicon was tested with synthetic data at 1440, 1024
and 390 px and at 200% browser zoom (1440 px window, 720 CSS px).
The walkthrough checks page width, keyboard interactions and axe rules, saves
15 views per size with reduced motion and prints the offline report.
It captures the browser viewport directly and checks for nonblank pixels
in the target region. Inspect each image as well, especially after zooming.

- **Acquire.** The connection, stock preview and chart, option request and
  sparse chain fit without page-level horizontal scrolling. The earlier
  options estimate extended past the phone viewport. Long labels and time
  estimates now wrap. A missing bar has a text explanation and a keyboard
  user can scroll through the selected contract's history. At 390 px
  the Sessions heading stays intact and the chart redraws its date and
  price labels at 15 CSS px when the display width changes.
- **Inspect.** Compare the example versions and tab from the filter through
  the table to Revised. Both 6.10 and 6.15 fit in the phone dialog. Escape
  restores focus to the finding. Check the rejected CSV row and the denied
  request in dark Data Health. Each has an explanation independent of color.
- **Dense tables.** The 125-row prices-only example keeps unknown terms
  unresolved. The comparison keeps column headings visible while scrolling.
  Next returns to the top of rows 51–100. Wide tables retain horizontal
  scrolling inside a labeled region to preserve column alignment. Focus
  that region and use the arrow keys, or open a finding for its values.
- **Report.** On narrow displays, scroll across the report to read all
  seven columns. The table previously squeezed headings into fragments.
  Print uses a separate landscape layout. The eight-row example produced
  two pages with repeated headings and both close prices.
- **Contrast.** Navy on white measures 9.44:1. Muted text on raised
  surfaces measures 6.14:1 in light mode and 7.75:1 in dark mode.
  The focus outline on a selected row measures 3.67:1 and 4.78:1
  respectively. Disabled controls remain dimmed.

Automated checks and keyboard inspection do not establish screen-reader
compatibility. Real phones, other browsers and physical printers remain
untested in this review.
