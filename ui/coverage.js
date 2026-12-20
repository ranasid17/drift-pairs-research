function renderCoverage(container, request, coverage, runs) {
  function element(tag, content, parent = container) {
    const node = document.createElement(tag);
    node.textContent = content;
    parent.append(node);
    return node;
  }

  container.replaceChildren();
  const count = coverage.expected_sessions;
  element('h3', 'Session coverage');
  if (!count) {
    element('p', 'No trading sessions were scheduled for these dates.');
    return;
  }

  element('strong', coverage.row_count + ' of ' + count + ' sessions available');
  if (!coverage.row_count) {
    element('p', 'The provider returned no bars for this range of scheduled sessions.');
  }
  const timeline = element('div', '');
  timeline.className = 'coverage-timeline';
  timeline.setAttribute('aria-hidden', 'true');
  let offset = 0;
  for (const run of runs) {
    const segment = element('span', '', timeline);
    segment.className = run.missing ? 'coverage-missing' : 'coverage-available';
    segment.style.width = (100 * run.count / count) + '%';
    if (offset + run.count === count) segment.style.right = '0';
    else segment.style.left = (100 * offset / count) + '%';
    offset += run.count;
  }
  const bounds = element('div', '');
  bounds.className = 'coverage-bounds';
  element('span', request.start, bounds);
  element('span', request.end, bounds);
  const legend = element('p', '');
  legend.className = 'coverage-legend';
  element('span', 'Available', legend).className = 'coverage-key available-key';
  element('span', 'Missing', legend).className = 'coverage-key missing-key';
  element('span', 'Width represents scheduled sessions', legend).className = 'muted';

  const missing = coverage.missing_sessions;
  if (!missing.length) {
    element('p', 'All scheduled sessions are available.');
    return;
  }

  function table(parent, label, columns) {
    const node = element('table', '', parent);
    node.className = 'coverage-table';
    node.setAttribute('aria-label', label);
    const headings = element('tr', '', element('thead', '', node));
    for (const column of columns) element('th', column, headings).scope = 'col';
    return element('tbody', '', node);
  }

  const gaps = table(container, 'Missing session ranges', ['Gap', 'Dates', 'Sessions']);
  for (const [index, run] of runs.entries()) {
    if (!run.missing) continue;
    let label = 'Within available history';
    if (!coverage.row_count) label = 'Entire range';
    else if (index === 0) label = 'Before first bar';
    else if (index === runs.length - 1) label = 'After last bar';
    const row = element('tr', '', gaps);
    element('th', label, row).scope = 'row';
    const period = element('td', '', row);
    period.className = 'date-range';
    renderDateRange(period, run.start, run.end);
    element('td', run.count, row);
    if (label === 'Before first bar' || label === 'After last bar') {
      const before = label === 'Before first bar';
      const note = element('small', before ? 'These dates may be outside your plan’s history window. ' :
        'Recent bars may still be awaiting the provider’s daily update. ', period);
      note.className = 'coverage-note';
      const link = element('a', before ? 'Massive history windows (opens in a new tab)' :
        'Massive daily availability (opens in a new tab)', note);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.href = before ? 'https://massive.com/knowledge-base/article/how-much-historical-stock-data-does-massive-have' :
        'https://massive.com/knowledge-base/article/on-the-free-basic-plan-when-can-i-pull-the-previous-trading-days-data';
    }
  }
  const detail = element('details', '');
  element('summary', 'Exact missing dates (' + missing.length + ')', detail);
  const viewport = element('div', '', detail);
  viewport.className = 'scroll coverage-dates';
  viewport.tabIndex = 0;
  viewport.setAttribute('role', 'region');
  viewport.setAttribute('aria-label', 'Exact missing dates');
  const dates = table(viewport, 'Exact missing dates', ['Date range', 'Sessions']);
  const ranges = [];
  for (const day of missing) {
    const previous = ranges.at(-1);
    // Only join adjacent calendar days. Weekends, holidays and available bars stay out.
    if (previous && Date.parse(day) - Date.parse(previous.end) === 86400000) {
      previous.end = day;
      previous.count++;
    } else {
      ranges.push({start: day, end: day, count: 1});
    }
  }
  for (const range of ranges) {
    const row = element('tr', '', dates);
    const period = element('td', '', row);
    period.className = 'date-range';
    renderDateRange(period, range.start, range.end);
    element('td', range.count, row);
  }
}

function priceBasisLabel(adjusted) {
  return adjusted ? 'Split-adjusted' : 'Unadjusted (raw)';
}
