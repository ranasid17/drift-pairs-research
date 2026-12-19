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

  const list = element('ul', '');
  list.className = 'coverage-ranges';
  for (const [index, run] of runs.entries()) {
    if (!run.missing) continue;
    let label = 'Within available history';
    if (!coverage.row_count) label = 'Entire range';
    else if (index === 0) label = 'Before first bar';
    else if (index === runs.length - 1) label = 'After last bar';
    const item = element('li', '', list);
    element('strong', label, item);
    element('span', (run.start === run.end ? run.start : run.start + ' through ' + run.end) +
      ' · ' + run.count + (run.count === 1 ? ' session' : ' sessions'), item);
    if (label === 'Before first bar') {
      const note = element('p', 'These dates may be outside your plan’s history window. ', item);
      const link = element('a', 'Massive history windows (opens in a new tab)', note);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.href = 'https://massive.com/knowledge-base/article/how-much-historical-stock-data-does-massive-have';
    } else if (label === 'After last bar') {
      const note = element('p', 'Recent bars may still be awaiting the provider’s daily update. ', item);
      const link = element('a', 'Massive daily availability (opens in a new tab)', note);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.href = 'https://massive.com/knowledge-base/article/on-the-free-basic-plan-when-can-i-pull-the-previous-trading-days-data';
    }
  }
  const detail = element('details', '');
  element('summary', 'Exact missing dates (' + missing.length + ')', detail);
  const dates = element('ul', '', detail);
  dates.className = 'coverage-dates';
  for (const day of missing) element('li', day, dates);
}
