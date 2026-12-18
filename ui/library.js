(() => {
  let selected = null, offset = 0, nextOffset = null, cursor = null;
  const $ = id => document.getElementById(id);
  async function get(path) {
    const response = await fetch('/api/v1/datasets' + path);
    const body = await response.json();
    if (!response.ok) throw Error(body.error?.message || 'Dataset unavailable.');
    return body;
  }
  async function list(more = false) {
    try {
      if (!more) { cursor = null; $('library-list').replaceChildren(); }
      const query = new URLSearchParams();
      if (cursor) query.set('cursor', cursor);
      const filter = $('library-filter').value.trim().toUpperCase();
      if (filter) query.set('ticker', filter);
      const page = await get('?' + query);
      for (const item of page.items) {
        const button = document.createElement('button');
        button.className = 'secondary';
        button.textContent = item.unavailable ? 'Unavailable dataset' :
          item.ticker + ' · ' + item.start + ' to ' + item.end + ' · ' + item.row_count + ' rows · ' + item.coverage.outcome;
        button.disabled = !!item.unavailable;
        button.onclick = () => open(item.id);
        $('library-list').append(button);
      }
      cursor = page.next_cursor;
      $('library-more').hidden = !cursor;
      $('library-status').textContent = $('library-list').children.length ? '' :
        cursor ? 'No matches on this page. Select More datasets.' : 'No saved datasets found.';
    } catch (error) { $('library-status').textContent = error.message; }
  }
  function draw(rows, missing) {
    const svg = $('dataset-chart');
    svg.replaceChildren();
    const values = rows.filter(row => row.close !== null).map(row => Number(row.close)).filter(Number.isFinite);
    $('dataset-chart-label').textContent = values.length ?
      'Close price on this page · range ' + Math.min(...values) + '–' + Math.max(...values) +
      ' · gaps indicate missing sessions' : 'No close prices to chart.';
    if (!values.length) return;
    const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
    let segment = [];
    function flush() {
      if (!segment.length) return;
      const line = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
      line.setAttribute('points', segment.join(' '));
      line.setAttribute('fill', 'none'); line.setAttribute('stroke', 'var(--chart-line)');
      line.setAttribute('stroke-width', '3'); svg.append(line); segment = [];
    }
    rows.forEach((row, index) => {
      if (index && missing.some(day => day > rows[index - 1].session_date && day < row.session_date)) flush();
      if (row.close == null) { flush(); return; }
      const x = rows.length === 1 ? 400 : 20 + index * 760 / (rows.length - 1);
      const y = 170 - (Number(row.close) - min) / span * 150;
      segment.push(x + ',' + y);
      const point = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      point.setAttribute('cx', x); point.setAttribute('cy', y); point.setAttribute('r', '3');
      point.setAttribute('fill', 'var(--chart-line)');
      const title = document.createElementNS('http://www.w3.org/2000/svg', 'title');
      title.textContent = row.session_date + ': ' + row.close; point.append(title); svg.append(point);
    });
    flush();
  }
  async function page() {
    try {
      const result = await get('/' + selected.id + '/bars?offset=' + offset);
      $('dataset-rows').replaceChildren();
      for (const row of result.items) {
        const tr = document.createElement('tr');
        for (const key of ['session_date', 'open', 'high', 'low', 'close', 'volume']) {
          const td = document.createElement('td');
          const value = row[key];
          td.textContent = value == null ? '—' : key === 'session_date' ? value :
            value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '');
          tr.append(td);
        }
        $('dataset-rows').append(tr);
      }
      draw(result.items, selected.coverage.missing_sessions);
      nextOffset = result.next_offset;
      $('dataset-prev').disabled = offset === 0;
      $('dataset-next').disabled = nextOffset === null;
      $('dataset-page').textContent = selected.row_count ? 'Rows ' + (offset + 1) + '–' + (offset + result.items.length) + ' of ' + selected.row_count + '. Chart shows this page.' : 'No bars were returned for this request.';
    } catch (error) { $('dataset-page').textContent = error.message; }
  }
  async function open(id) {
    try {
      selected = await get('/' + id); offset = 0;
      $('dataset-view').hidden = false;
      $('dataset-title').textContent = selected.ticker + ' · vendor daily bars, unadjusted';
      $('dataset-summary').textContent = 'Requested ' + selected.start + ' through ' + selected.end + '. Observed ' + (selected.observed_start || 'no rows') + (selected.observed_end ? ' through ' + selected.observed_end : '') + '. Acquired ' + (selected.acquired_at ? new Date(selected.acquired_at).toLocaleString() : 'unknown') + '.';
      $('dataset-coverage').textContent = 'Coverage: ' + selected.coverage.outcome + '. Missing sessions: ' + (selected.coverage.missing_sessions.join(', ') || 'None') + '.';
      $('dataset-lineage').textContent = selected.page_count + ' source pages · daily contract ' + selected.daily_contract + ' · Parquet SHA-256 ' + selected.parquet_hash;
      $('dataset-export').href = '/api/v1/datasets/' + id + '/parquet';
      await page();
      $('dataset-title').scrollIntoView({block:'nearest'});
    } catch (error) { $('library-status').textContent = error.message; }
  }
  $('dataset-prev').onclick = () => { offset = Math.max(0, offset - 100); page(); };
  $('dataset-next').onclick = () => { if (nextOffset !== null) { offset = nextOffset; page(); } };
  $('library-search').onclick = () => list();
  $('library-more').onclick = () => list(true);
  window.addEventListener('drift-dataset-saved', () => list());
  list();
})();
