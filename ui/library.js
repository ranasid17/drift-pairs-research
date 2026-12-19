(() => {
  let cursor = null, selection = 0;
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
        button.onclick = () => {
          const hash = '#saved/' + item.id;
          if (location.hash === hash) open(item.id);
          else location.hash = hash;
        };
        $('library-list').append(button);
      }
      cursor = page.next_cursor;
      $('library-more').hidden = !cursor;
      $('library-status').textContent = $('library-list').children.length ? '' :
        cursor ? 'No matches on this page. Select More datasets.' : 'No saved datasets found.';
    } catch (error) { $('library-status').textContent = error.message; }
  }
  const columns = ['session_date', 'open', 'high', 'low', 'close', 'volume'];
  const headers = [...document.querySelectorAll('#dataset-table th')];
  const chart = $('dataset-chart'), slider = $('dataset-session');
  const table = $('dataset-table'), values = $('dataset-values');
  let bars = [], missing = [], index = 0, rowNodes = new Map();
  let sortColumn = 0, direction = 1, geometry, highlighted;
  const usd = new Intl.NumberFormat('en-US', {
    style: 'currency', currency: 'USD', maximumFractionDigits: 4,
  });

  function display(value) {
    return value == null ? '—' : String(value).replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '');
  }

  function shape(tag, attributes, label) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (label != null) node.textContent = label;
    chart.append(node);
    return node;
  }

  function draw() {
    chart.replaceChildren();
    geometry = null;
    const close = bars.filter(row => row.close != null).map(row => Number(row.close));
    const width = chart.clientWidth;
    if (!close.length || width < 160) return;
    const minimum = Math.min(...close), maximum = Math.max(...close);
    const padding = maximum === minimum ? Math.max(Math.abs(maximum) * .015, .01) : 0;
    const low = minimum - padding, high = maximum + padding;
    const height = 230, top = 16, bottom = 201;
    const left = Math.max(62, usd.format(high).length * 8 + 12), right = width - 16;
    const dates = bars.map(row => Date.parse(row.session_date));
    const range = dates.at(-1) - dates[0];
    const x = i => range ? left + (dates[i] - dates[0]) / range * (right - left) : (left + right) / 2;
    const y = value => bottom - (Number(value) - low) / (high - low) * (bottom - top);
    chart.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    for (let i = 0; i <= 4; i++) {
      const value = low + (high - low) * i / 4;
      shape('line', {x1:left, x2:right, y1:y(value), y2:y(value), stroke:'var(--border)'});
      shape('text', {x:left - 8, y:y(value) + 4, 'text-anchor':'end', fill:'var(--muted)', 'font-size':11},
        usd.format(value));
    }
    const tickCount = range ? Math.max(2, Math.min(5, Math.floor((right - left) / 110))) : 1;
    for (let i = 0; i < tickCount; i++) {
      const fraction = tickCount === 1 ? .5 : i / (tickCount - 1);
      const date = new Date(dates[0] + range * fraction).toISOString().slice(0,10);
      const anchor = tickCount === 1 ? 'middle' : i === 0 ? 'start' : i === tickCount - 1 ? 'end' : 'middle';
      shape('text', {x:left + fraction * (right - left), y:220, 'text-anchor':anchor,
        fill:'var(--muted)', 'font-size':11}, date);
    }
    let points = [], gap = 0;
    function flush() {
      if (points.length > 1) shape('polyline', {points:points.join(' '), fill:'none',
        stroke:'var(--chart-line)', 'stroke-width':2, 'stroke-linejoin':'round'});
      points = [];
    }
    bars.forEach((row, i) => {
      while (missing[gap] < row.session_date) {
        if (i && missing[gap] > bars[i - 1].session_date) flush();
        gap++;
      }
      if (row.close == null) return flush();
      points.push(x(i) + ',' + y(row.close));
      shape('circle', {cx:x(i), cy:y(row.close), r:bars.length > 100 ? 1.35 : 3, fill:'var(--chart-line)'});
    });
    flush();
    const guide = {stroke:'var(--chart-cursor)', 'stroke-dasharray':'4 3', 'pointer-events':'none'};
    geometry = {x, y, vertical:shape('line', {...guide, y1:top, y2:bottom}),
      horizontal:shape('line', {...guide, x1:left, x2:right})};
    inspect(index);
  }

  function inspect(next, scroll = false) {
    const row = bars[next];
    if (!row) return;
    index = next;
    slider.value = next;
    slider.setAttribute('aria-valuetext', row.session_date);
    values.textContent = row.session_date + ' · ' + columns.slice(1).map(key =>
      key[0].toUpperCase() + key.slice(1) + ' ' + display(row[key])).join(' · ');
    if (geometry) {
      const {x, y, vertical, horizontal} = geometry;
      vertical.setAttribute('x1', x(next));
      vertical.setAttribute('x2', x(next));
      horizontal.style.display = row.close == null ? 'none' : '';
      if (row.close != null) {
        horizontal.setAttribute('y1', y(row.close));
        horizontal.setAttribute('y2', y(row.close));
      }
    }
    highlighted?.classList.remove('selected');
    highlighted = rowNodes.get(row.session_date);
    highlighted?.classList.add('selected');
    if (scroll && highlighted) {
      const bounds = table.getBoundingClientRect(), rowBounds = highlighted.getBoundingClientRect();
      const top = bounds.top + table.querySelector('thead').offsetHeight;
      if (rowBounds.top < top) table.scrollTop += rowBounds.top - top;
      else if (rowBounds.bottom > bounds.bottom) table.scrollTop += rowBounds.bottom - bounds.bottom;
    }
  }

  function renderTable() {
    const key = columns[sortColumn];
    const rows = [...bars].sort((a, b) => {
      if (a[key] == null) return b[key] == null ? 0 : 1;
      if (b[key] == null) return -1;
      return direction * (sortColumn === 0 ? a[key].localeCompare(b[key]) : Number(a[key]) - Number(b[key]));
    });
    headers.forEach((header, i) => {
      header.removeAttribute('aria-sort');
      if (i === sortColumn) header.setAttribute('aria-sort', direction === 1 ? 'ascending' : 'descending');
      header.firstChild.lastChild.textContent = i === sortColumn ? (direction === 1 ? ' ↑' : ' ↓') : '';
    });
    const fragment = document.createDocumentFragment();
    rowNodes = new Map();
    for (const row of rows) {
      const tr = document.createElement('tr');
      for (const key of columns) {
        const td = document.createElement('td');
        td.textContent = display(row[key]);
        tr.append(td);
      }
      rowNodes.set(row.session_date, tr);
      fragment.append(tr);
    }
    $('dataset-rows').replaceChildren(fragment);
    table.scrollTop = 0;
    inspect(index);
  }

  headers.forEach((header, i) => {
    const button = document.createElement('button'), arrow = document.createElement('span');
    button.type = 'button';
    button.textContent = header.textContent;
    arrow.setAttribute('aria-hidden', 'true');
    button.append(arrow);
    header.replaceChildren(button);
    button.onclick = () => {
      direction = sortColumn === i ? -direction : 1;
      sortColumn = i;
      renderTable();
    };
  });
  slider.oninput = () => inspect(Number(slider.value), true);
  function pointAt(event) {
    if (!geometry) return;
    const x = event.clientX - chart.getBoundingClientRect().left;
    let nearest = 0;
    for (let i = 1; i < bars.length; i++) {
      if (Math.abs(geometry.x(i) - x) < Math.abs(geometry.x(nearest) - x)) nearest = i;
    }
    if (nearest !== index) inspect(nearest, true);
  }
  chart.onpointerdown = pointAt;
  chart.onpointermove = event => { if (event.pointerType === 'mouse' || event.buttons) pointAt(event); };
  new ResizeObserver(draw).observe(chart);

  function showBars(rows, missingSessions) {
    bars = rows;
    missing = [...missingSessions].sort();
    index = sortColumn = 0;
    direction = 1;
    const hasPrices = rows.some(row => row.close != null);
    chart.toggleAttribute('hidden', !hasPrices);
    $('dataset-inspect').hidden = !rows.length;
    slider.max = Math.max(0, rows.length - 1);
    slider.disabled = rows.length < 2;
    values.textContent = '';
    renderTable();
    draw();
    $('dataset-chart-label').textContent = hasPrices ? 'Daily close · USD · breaks mark missing sessions' :
      'No close prices to chart.';
    $('dataset-page').textContent = rows.length ? rows.length + (rows.length === 1 ? ' saved row' : ' saved rows') : 'No bars were returned.';
  }

  async function open(id) {
    const current = ++selection;
    $('dataset-view').hidden = true;
    $('dataset-status').textContent = 'Loading saved history…';
    try {
      const [selected, result] = await Promise.all([get('/' + id), get('/' + id + '/bars?view=full')]);
      if (current !== selection) return;
      $('dataset-view').hidden = false;
      $('dataset-title').textContent = selected.ticker + ' · vendor daily bars, unadjusted';
      $('dataset-summary').textContent = 'Requested ' + selected.start + ' through ' + selected.end + '. Observed ' + (selected.observed_start || 'no rows') + (selected.observed_end ? ' through ' + selected.observed_end : '') + '. Acquired ' + (selected.acquired_at ? new Date(selected.acquired_at).toLocaleString() : 'unknown') + '.';
      $('dataset-coverage-box').open = false;
      $('dataset-coverage-label').textContent = 'Coverage · ' + selected.coverage.outcome;
      renderCoverage($('dataset-coverage'), selected, selected.coverage, selected.coverage_runs);
      $('dataset-lineage').textContent = selected.page_count + ' source pages · daily contract ' + selected.daily_contract + ' · Parquet SHA-256 ' + selected.parquet_hash;
      $('dataset-export').href = '/api/v1/datasets/' + id + '/parquet';
      showBars(result.items, selected.coverage.missing_sessions);
      $('dataset-status').textContent = '';
      $('dataset-title').focus({preventScroll:true});
      $('dataset-title').scrollIntoView({block:'nearest'});
    } catch (error) {
      if (current === selection) $('dataset-status').textContent = error.message;
    }
  }
  function openFromRoute() {
    const id = /^#saved\/([a-f0-9]{64})$/.exec(location.hash)?.[1];
    if (id) open(id);
    else {
      selection++;
      $('dataset-status').textContent = '';
      $('dataset-view').hidden = true;
    }
  }
  window.addEventListener('hashchange', openFromRoute);
  $('library-search').onclick = () => list();
  $('library-more').onclick = () => list(true);
  window.addEventListener('drift-dataset-saved', () => list());
  list();
  openFromRoute();
})();
