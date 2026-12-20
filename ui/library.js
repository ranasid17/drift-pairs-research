(() => {
  let cursor = null, filter = '', basis = '', coverage = '', catalogRequest = 0, selection = 0;
  const $ = id => document.getElementById(id);
  const savedTime = new Intl.DateTimeFormat(undefined, {
    year: 'numeric', month: 'short', day: 'numeric',
    hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
  });

  function time(value, label = value) {
    const element = document.createElement('time');
    element.dateTime = value;
    element.textContent = label;
    return element;
  }

  function showAcquisition(container, acquired) {
    if (acquired) container.replaceChildren(time(acquired, savedTime.format(new Date(acquired))));
    else container.textContent = 'Unknown';
  }
  async function get(path) {
    const response = await fetch('/api/v1/datasets' + path);
    const body = await response.json();
    if (!response.ok) throw Error(body.error?.message || 'Dataset unavailable.');
    return body;
  }

  const catalog = $('library-table'), results = $('library-list');
  const groups = new Map();
  let catalogCount = 0;
  const catalogResize = new ResizeObserver(() => {
    if (catalog.hidden || !catalog.clientWidth) return;
    const sideways = catalog.scrollWidth > catalog.clientWidth;
    const vertical = catalog.scrollHeight > catalog.clientHeight;
    const hint = $('library-table-hint');
    hint.textContent = sideways ? 'Scroll sideways to see all columns.' :
      vertical ? 'Scroll within the list to see more datasets.' : '';
    hint.hidden = !hint.textContent;
  });
  catalogResize.observe(catalog);
  catalogResize.observe(results);

  function catalogRow(item) {
    const row = document.createElement('tr');
    if (item.unavailable) {
      const status = row.insertCell();
      status.colSpan = 5;
      status.textContent = 'Unavailable dataset';
      return row;
    }

    const openButton = document.createElement('button');
    openButton.className = 'library-ticker date-range';
    openButton.type = 'button';
    renderDateRange(openButton, item.start, item.end);
    openButton.setAttribute('aria-label', openButton.textContent + ' · ' + item.ticker);
    openButton.onclick = () => {
      const hash = '#saved/' + item.id;
      if (location.hash === hash) open(item.id);
      else location.hash = hash;
    };
    row.insertCell().append(openButton);
    row.insertCell().textContent = priceBasisLabel(item.adjusted);
    const rows = row.insertCell();
    rows.className = 'row-count';
    rows.textContent = item.row_count;
    const coverage = row.insertCell();
    coverage.className = 'library-coverage ' + item.coverage.outcome;
    coverage.textContent = item.coverage.outcome;
    showAcquisition(row.insertCell(), item.acquired_at);
    return row;
  }

  function appendDataset(item) {
    const ticker = item.ticker || 'Unknown ticker';
    if (!groups.has(ticker)) {
      const group = $('catalog-group-template').content.firstElementChild.cloneNode(true);
      group.querySelector('strong').textContent = ticker;
      group.querySelector('table').setAttribute('aria-label', ticker + ' saved datasets');
      groups.set(ticker, {
        disclosure: group, rows: group.querySelector('tbody'), count: group.querySelector('.catalog-count'),
      });
      results.append(group);
    }
    const group = groups.get(ticker);
    group.rows.append(catalogRow(item));
    const count = group.rows.rows.length;
    group.count.textContent = count + (count === 1 ? ' dataset' : ' datasets');
    catalogCount++;
  }

  async function list(more = false) {
    const moreButton = $('library-more'), status = $('library-status');
    if (more && (!cursor || moreButton.disabled)) return;
    const request = ++catalogRequest;
    if (!more) {
      cursor = null;
      moreButton.hidden = true;
      results.replaceChildren();
      groups.clear();
      catalogCount = 0;
      catalog.scrollTop = 0;
      catalog.scrollLeft = 0;
      catalog.hidden = true;
      $('library-table-hint').hidden = true;
    }
    moreButton.disabled = true;
    results.setAttribute('aria-busy', 'true');
    status.textContent = more ? 'Loading more datasets…' : 'Loading saved downloads…';
    status.classList.remove('problem');
    const query = new URLSearchParams();
    if (cursor) query.set('cursor', cursor);
    if (basis) query.set('basis', basis);
    if (coverage) query.set('coverage', coverage);
    if (filter) query.set('ticker', filter);
    try {
      const page = await get('?' + query);
      if (request !== catalogRequest) return;
      page.items.forEach(appendDataset);
      if (!more && groups.size === 1) groups.values().next().value.disclosure.open = true;
      cursor = page.next_cursor;
      moreButton.hidden = !cursor;
      const count = catalogCount;
      catalog.hidden = !count;
      status.textContent = count ? count + (count === 1 ? ' dataset shown.' : ' datasets shown.') :
        basis || coverage ? 'No saved datasets match these filters.' :
        filter ? 'No saved datasets match “' + filter + '”.' :
        $('opt-library').hidden ? 'No saved downloads yet.' : 'No saved stock or ETF downloads yet.';
    } catch {
      if (request !== catalogRequest) return;
      status.textContent = more ? 'Could not load more datasets. Retry or start a new search.' :
        'Could not search saved data. Check the ticker and local service, then try again.';
      status.classList.add('problem');
    } finally {
      if (request === catalogRequest) {
        results.removeAttribute('aria-busy');
        moreButton.disabled = false;
      }
    }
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

  function groupedNumber(value) {
    const [whole, fraction] = display(value).split('.');
    const integer = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return fraction == null ? integer : integer + '.' + fraction;
  }

  function shape(tag, attributes, label) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (label != null) node.textContent = label;
    chart.append(node);
    return node;
  }

  const style = $('chart-type'), from = $('chart-start'), through = $('chart-end');
  let historyRows = [], first = 0, priceBasis = '';

  function setRange(start, count) {
    const selected = bars[index];
    first = Math.max(0, Math.min(start, historyRows.length - count));
    bars = historyRows.slice(first, first + count);
    index = Math.max(0, bars.indexOf(selected));
    from.value = bars[0].session_date;
    through.value = bars.at(-1).session_date;
    $('chart-error').textContent = '';
    $('zoom-in').disabled = count <= 1;
    $('zoom-out').disabled = count === historyRows.length;
    slider.max = count - 1;
    slider.disabled = count < 2;
    inspect(index, true);
    draw();
  }

  function zoom(factor) {
    const count = Math.min(historyRows.length, Math.ceil(bars.length * factor));
    // Keep the inspected bar at the same relative position while zooming.
    const fraction = bars.length === 1 ? .5 : index / (bars.length - 1);
    setRange(first + index - Math.round(fraction * (count - 1)), count);
  }
  $('zoom-in').onclick = () => zoom(.5);
  $('zoom-out').onclick = () => zoom(2);
  $('chart-reset').onclick = () => setRange(0, historyRows.length);
  $('chart-controls').onsubmit = event => {
    event.preventDefault();
    const start = historyRows.findIndex(row => row.session_date >= from.value);
    const end = historyRows.findLastIndex(row => row.session_date <= through.value);
    if (start < 0 || end < start) {
      $('chart-error').textContent = 'Choose an ordered date range containing at least one saved session.';
      return;
    }
    setRange(start, end - start + 1);
  };
  style.onchange = draw;

  function draw() {
    chart.replaceChildren();
    geometry = null;
    const candles = style.value === 'candles';
    const prices = bars.flatMap(row => candles ? [row.low, row.high] : [row.close])
      .filter(value => value != null).map(Number);
    const width = chart.clientWidth;
    if (!prices.length || width < 160) return;
    const title = (candles ? 'Daily candles (hollow up, filled down)' : 'Daily close') +
      ' · USD · ' + priceBasis + ' · Volume below · Breaks mark missing sessions';
    chart.setAttribute('aria-label', title);
    $('dataset-chart-label').textContent = title + ' · ' + bars[0].session_date + ' to ' + bars.at(-1).session_date;
    $('chart-details').hidden = false;
    $('chart-description').textContent = (candles ? 'Daily candles · Blue hollow bodies mean close ≥ open. Red filled bodies mean close < open. Wicks show the session high and low.' : 'Daily close') + ' · USD · Volume below';
    $('chart-basis').textContent = priceBasis;
    renderDateRange($('chart-range'), bars[0].session_date, bars.at(-1).session_date);
    const minimum = Math.min(...prices), maximum = Math.max(...prices);
    const padding = maximum === minimum ? Math.max(Math.abs(maximum) * .015, .01) : 0;
    const low = minimum - padding, high = maximum + padding;
    const height = 310, top = 16, bottom = 201;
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
    const barWidth = Math.max(1, Math.min(14, (right - left) * .75 / (range / 86400000 + 1)));
    const peak = Math.max(...bars.map(row => Number(row.volume)));
    const baseline = 296;
    const axis = {x:left - 8, 'text-anchor':'end', fill:'var(--muted)', 'font-size':11};
    shape('text', {...axis, y:246}, 'Volume');
    shape('text', {...axis, y:261}, new Intl.NumberFormat('en-US', {notation:'compact'}).format(peak));
    shape('text', {...axis, y:baseline}, '0');
    shape('line', {x1:left, x2:right, y1:baseline, y2:baseline, stroke:'var(--border)'});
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
      const body = {x:x(i) - barWidth / 2, width:barWidth};
      if (peak && Number(row.volume) > 0) {
        const height = Math.max(1, Number(row.volume) / peak * 60);
        shape('rect', {...body, class:'volume', y:baseline - height, height, fill:'var(--chart-line)', opacity:.7});
      }
      if (row.close == null) return flush();
      if (candles) {
        if ([row.open, row.low, row.high].some(value => value == null)) return;
        const up = Number(row.close) >= Number(row.open);
        const stroke = up ? 'var(--chart-line)' : 'var(--error)';
        shape('line', {x1:x(i), x2:x(i), y1:y(row.high), y2:y(row.low), stroke});
        shape('rect', {...body, class:'candle', y:Math.min(y(row.open), y(row.close)),
          height:Math.max(1, Math.abs(y(row.open) - y(row.close))), stroke,
          fill:up ? 'var(--raised)' : stroke});
        return;
      }
      points.push(x(i) + ',' + y(row.close));
      shape('circle', {cx:x(i), cy:y(row.close), r:bars.length > 100 ? 1.35 : 3, fill:'var(--chart-line)'});
    });
    flush();
    const guide = {stroke:'var(--chart-cursor)', 'stroke-dasharray':'4 3', 'pointer-events':'none'};
    geometry = {x, y, vertical:shape('line', {...guide, y1:top, y2:baseline}),
      horizontal:shape('line', {...guide, x1:left, x2:right})};
    inspect(index);
  }

  function inspect(next, scroll = false, speak = false) {
    const row = bars[next];
    if (!row) return;
    index = next;
    slider.value = next;
    slider.setAttribute('aria-valuetext', row.session_date + ', close ' + display(row.close));
    const numeric = columns.slice(1).map(key => groupedNumber(row[key]));
    updateSessionReadout($('dataset-readout-row'), [row.session_date, ...numeric]);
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
    highlighted?.removeAttribute('aria-current');
    highlighted = rowNodes.get(row.session_date);
    highlighted?.classList.add('selected');
    highlighted?.setAttribute('aria-current', 'true');
    if (speak) announce(values.textContent);
    if (scroll && highlighted) {
      const bounds = table.getBoundingClientRect(), rowBounds = highlighted.getBoundingClientRect();
      const top = bounds.top + table.querySelector('thead').offsetHeight;
      if (rowBounds.top < top) table.scrollTop += rowBounds.top - top;
      else if (rowBounds.bottom > bounds.bottom) table.scrollTop += rowBounds.bottom - bounds.bottom;
    }
  }

  function renderTable() {
    const key = columns[sortColumn];
    const rows = [...historyRows].sort((a, b) => {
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
        td.textContent = key === 'session_date' ? row[key] : groupedNumber(row[key]);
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
    if (i > 0) button.onfocus = () => {
      const buttonBounds = button.getBoundingClientRect();
      const frozenEdge = headers[0].getBoundingClientRect().right;
      if (buttonBounds.left < frozenEdge + 3) {
        table.scrollLeft -= frozenEdge + 3 - buttonBounds.left;
      }
    };
    button.onclick = () => {
      direction = sortColumn === i ? -direction : 1;
      sortColumn = i;
      renderTable();
    };
  });
  slider.oninput = () => inspect(Number(slider.value), true, true);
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
  const resizeTable = new ResizeObserver(() => {
    $('dataset-table-hint').hidden = table.scrollWidth <= table.clientWidth;
  });
  resizeTable.observe(table);
  resizeTable.observe(table.querySelector('table'));

  function showBars(rows, missingSessions, adjusted) {
    historyRows = bars = rows;
    geometry = null;
    priceBasis = priceBasisLabel(adjusted);
    style.value = 'line';
    $('chart-error').textContent = '';
    missing = [...missingSessions].sort();
    index = sortColumn = 0;
    direction = 1;
    const hasPrices = rows.some(row => row.close != null);
    chart.toggleAttribute('hidden', !hasPrices);
    $('dataset-inspect').hidden = !rows.length;
    $('dataset-readout').hidden = !rows.length;
    $('dataset-inspect-help').hidden = !rows.length;
    $('chart-controls').hidden = !hasPrices;
    values.textContent = '';
    renderTable();
    if (hasPrices) {
      from.min = through.min = rows[0].session_date;
      from.max = through.max = rows.at(-1).session_date;
      setRange(0, rows.length);
    } else {
      chart.replaceChildren();
      $('chart-details').hidden = true;
      $('dataset-chart-label').textContent = 'No close prices to chart.';
    }
    $('dataset-page').textContent = rows.length ? rows.length + (rows.length === 1 ? ' saved row' : ' saved rows') : 'No bars were returned.';
  }

  async function remove(item, current) {
    const summary = [item.ticker, priceBasisLabel(item.adjusted), item.start + ' to ' + item.end].join(' · ');
    if (!confirm('Delete from Saved data?\n\n' + summary + '\nID ' + item.id +
      '\n\nThe entry and export links will disappear. Local files and download evidence stay on disk.')) return;
    const button = $('dataset-delete');
    button.disabled = true;
    try {
      await window.removeSavedDataset(item.id);
      list();
      if (current !== selection) return;
      location.hash = '#saved';
      $('library-catalog').open = true;
      $('library-filter').focus();
      announce('Removed ' + summary + ' from Saved data.');
    } catch {
      if (current === selection) $('dataset-status').textContent =
        'Could not confirm removal. Reload Saved data to check before retrying.';
    } finally {
      button.disabled = false;
    }
  }

  async function open(id) {
    const current = ++selection;
    const focus = document.activeElement;
    $('dataset-view').hidden = true;
    $('dataset-status').textContent = 'Loading saved history…';
    try {
      const [selected, result] = await Promise.all([get('/' + id), get('/' + id + '/bars?view=full')]);
      if (current !== selection) return;
      $('dataset-view').hidden = false;
      $('dataset-title').textContent = selected.ticker + ' · Vendor daily bars · ' + priceBasisLabel(selected.adjusted);
      $('dataset-basis').textContent = priceBasisLabel(selected.adjusted);
      renderDateRange($('dataset-requested'), selected.start, selected.end);
      renderDateRange($('dataset-observed'), selected.observed_start, selected.observed_end);
      showAcquisition($('dataset-acquired'), selected.acquired_at);
      $('dataset-coverage-box').open = false;
      $('dataset-coverage-label').textContent = 'Coverage · ' + selected.coverage.outcome;
      renderCoverage($('dataset-coverage'), selected, selected.coverage, selected.coverage_runs);
      renderLineage($('dataset-lineage'), {
        pages: selected.page_count, parent: selected.parent_id, id, checksum: selected.parquet_hash, contract: selected.daily_contract,
        path: 'downloads/v1/datasets/' + id + '/bars.parquet',
      });
      $('dataset-export').href = '/api/v1/datasets/' + id + '/parquet';
      $('dataset-csv').href = '/api/v1/datasets/' + id + '/csv';
      $('dataset-update').onclick = () => window.prepareUpdate(selected);
      $('dataset-delete').onclick = () => remove(selected, current);
      showBars(result.items, selected.coverage.missing_sessions, selected.adjusted);
      $('dataset-status').textContent = '';
      if (document.activeElement === focus || document.activeElement === document.body) {
        $('dataset-title').focus();
      } else {
        announce('Saved history loaded for ' + selected.ticker + '.');
      }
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
  $('library-controls').onsubmit = event => {
    event.preventDefault();
    basis = $('library-basis').value;
    coverage = $('library-coverage').value;
    filter = $('library-filter').value.trim().toUpperCase();
    list();
  };
  $('library-clear').onclick = () => {
    $('library-basis').value = basis = '';
    $('library-coverage').value = coverage = '';
    $('library-filter').value = filter = '';
    $('library-filter').focus();
    list();
  };
  $('library-more').onclick = () => list(true);
  window.addEventListener('drift-dataset-saved', () => list());
  list();
  openFromRoute();
})();
