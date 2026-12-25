(() => {
  const api = window.optionsApi;
  let plan, job, busy = false, pause = false, generation = 0;
  let chains = [], sessions = [], history = [], revision = 0, libraryRevision = 0;
  const status = $('opt-status');
  const downloadStatus = $('opt-download-status');
  const unique = values => [...new Set(values)].sort();
  const price = value => value == null ? '—' : '$' + Number(value).toLocaleString('en-US',
    {minimumFractionDigits: 2, maximumFractionDigits: 6});

  function mode() {
    const options = $('asset-type').value === 'options';
    $('request-fields').classList.toggle('options-fields', options);
    $('stock-help').hidden = options;
    $('options-help').hidden = !options;
    $('stock-builder').hidden = options;
    $('option-builder').hidden = !options;
    if (options) {
      $('opt-from').value ||= $('to').value;
      $('opt-to').value ||= $('to').value;
    }
  }
  $('asset-type').onchange = mode;

  function controls() {
    $('asset-type').disabled = busy;
    $('opt-search-fields').disabled = $('opt-filter-fields').disabled = $('opt-find').disabled = busy;
    $('opt-preview').disabled = busy || !$('opt-expiry').value || !$('opt-filter-error').hidden;
    $('opt-download').disabled = busy;
    $('opt-pause').hidden = !busy || !job;
    $('opt-resume').hidden = $('opt-cancel').hidden = busy || !job;
  }

  function reset() {
    plan = job = null;
    $('opt-review').hidden = $('opt-open').hidden = true;
    status.textContent = $('opt-error').textContent = '';
    $('opt-progress').hidden = downloadStatus.hidden = true;
    downloadStatus.textContent = '';
    controls();
  }

  window.addEventListener('drift-connection', () => {
    generation++;
    busy = false;
    clearListings();
    reset();
  });
  const query = () => ({symbol: $('opt-symbol').value.trim().toUpperCase(),
    start: $('opt-from').value, end: $('opt-to').value});
  const expiries = () => [$('opt-expiry').value, $('opt-second').value].filter(Boolean);
  const dates = new Map();

  function clearListings() {
    chains = [];
    sessions = [];
    dates.clear();
    $('opt-find').textContent = 'Find listings';
    $('opt-stop').hidden = $('opt-counts').hidden = $('opt-filters').hidden = $('opt-filter-error').hidden = true;
    $('opt-preview').disabled = true;
    for (const [key, label] of [['expiry','Find listings first'], ['second','None'], ['low','Any'], ['high','Any']]) {
      $('opt-' + key).replaceChildren(new Option(label, ''));
      $('opt-' + key).disabled = true;
    }
  }

  function optionsForDates(except) {
    return [...dates.keys()].sort().filter(date => date !== except).map(date =>
      new Option(date + ' (' + dates.get(date).size + '/' + sessions.length + ' sessions)', date));
  }

  function summarize() {
    const selected = expiries();
    const first = $('opt-expiry').value;
    const right = $('opt-right').value;
    const low = Number($('opt-low').value), high = Number($('opt-high').value || Infinity);
    const tickers = new Set(), coverage = [];
    let days = 0, pairs = 0;
    const matches = new Map(selected.map(date => [date, 0]));
    for (const date of selected) {
      const listed = [...dates.get(date)];
      coverage.push([date, listed.length + ' of ' + sessions.length + ' sessions listed, ' +
        listed[0] + ' through ' + listed.at(-1)]);
      pairs += sessions.filter(day => day.session <= date).length;
    }
    for (const chain of chains) {
      for (const [date, side, strike, ticker] of chain.listings) {
        if (!selected.includes(date) || (right !== 'both' && right !== side) || strike < low || strike > high) continue;
        matches.set(date, matches.get(date) + 1);
        tickers.add(ticker);
        days++;
      }
    }
    coverage.forEach(row => { row[1] += ', ' + matches.get(row[0]) + ' matching contract days'; });
    $('opt-counts').hidden = !first;
    renderRows('opt-summary', [...coverage, ['Contracts', tickers.size + ' of 48'],
      ['Contract days', days + ' of 480'], ['Session and expiration pairs', pairs + ' of 64'],
      ['Estimated price requests', days]]);
    const error = !first ? '' : low > high ? 'Minimum strike exceeds maximum strike.' :
      pairs > 64 ? 'Shorten the dates or remove the second expiration to stay within 64 pairs.' :
      [...matches.values()].includes(0) ? 'An expiration has no matches. Widen the strikes, change sides or remove it.' :
      tickers.size > 48 || days > 480 ? 'Narrow the strikes or dates to stay within 48 contracts and 480 contract days.' : '';
    $('opt-filter-error').textContent = error;
    $('opt-filter-error').hidden = !error;
    $('opt-preview').disabled = !first || Boolean(error);
  }

  function updateFilters() {
    const first = $('opt-expiry').value, second = $('opt-second').value;
    $('opt-second').replaceChildren(new Option('None', ''), ...optionsForDates(first));
    if (first && first !== second) $('opt-second').value = second;
    $('opt-second').disabled = !first || dates.size < 2;
    const selected = expiries(), right = $('opt-right').value;
    const strikes = new Set();
    for (const chain of chains) {
      for (const [date, side, strike] of chain.listings) {
        if (selected.includes(date) && (right === 'both' || side === right)) strikes.add(Number(strike));
      }
    }
    for (const id of ['opt-low','opt-high']) {
      $(id).disabled = !first;
      $(id).replaceChildren(new Option('Any', ''), ...[...strikes].sort((a,b) => a-b).map(s => new Option(price(s), s)));
    }
    summarize();
  }

  $('option-form').oninput = event => {
    reset();
    const id = event.target.id;
    if (['opt-symbol','opt-from','opt-to'].includes(id)) {
      if (busy) { generation++; busy = false; controls(); }
      clearListings();
    } else if (dates.size) {
      if (['opt-low','opt-high'].includes(id)) summarize();
      else updateFilters();
    }
  };

  async function execute(task) {
    if (busy) return;
    const current = ++generation;
    busy = true;
    pause = false;
    $('opt-error').textContent = '';
    controls();
    async function request(path, data) {
      const result = await api(path, data);
      if (current !== generation) throw Error('Session changed.');
      return result;
    }
    try {
      await task(request);
    } catch (error) {
      if (current === generation) {
        status.textContent = '';
        $('opt-progress').hidden = true;
        $('opt-error').textContent = error.message || 'Request interrupted. Check Saved data and reconnect.';
      }
    } finally {
      if (current === generation) {
        busy = false;
        controls();
        if (location.hash.startsWith('#saved')) refresh();
      }
    }
  }

  $('opt-stop').onclick = () => {
    pause = true;
    $('opt-stop').disabled = true;
    status.textContent = 'Stopping after this session…';
  };
  $('opt-find').onclick = () => {
    if (busy) return;
    reset();
    if (sessions.length && chains.length === sessions.length) clearListings();
    execute(async request => {
      const {requests} = await request('schedule', query());
      sessions = requests;
      $('opt-stop').hidden = false;
      $('opt-stop').disabled = false;
      $('opt-find').textContent = 'Resume search';
      try {
        for (const item of requests.slice(chains.length)) {
          $('opt-progress').hidden = false;
          status.textContent = 'Checking listings ' + (chains.length + 1) + ' of ' + requests.length;
          $('opt-progress-session').textContent = item.session;
          chains.push(await request('discover', item));
          if (pause && chains.length < requests.length) {
            status.textContent = 'Stopped. Resume search to finish checking listings.';
            return;
          }
        }
      } finally {
        $('opt-stop').hidden = true;
      }
      $('opt-progress').hidden = true;
      $('opt-find').textContent = 'Refresh listings';
      chains.forEach((chain, i) => {
        for (const [date] of chain.listings) {
          if (!dates.has(date)) dates.set(date, new Set());
          dates.get(date).add(sessions[i].session);
        }
      });
      if (!dates.size) throw Error('No options listed. Check the ticker or change the dates.');
      $('opt-expiry').replaceChildren(new Option('Choose expiration', ''), ...optionsForDates());
      $('opt-filters').hidden = false;
      $('opt-expiry').disabled = false;
      requestAnimationFrame(() => $('opt-expiry').focus());
    });
  };

  for (const id of ['opt-symbol', 'opt-from', 'opt-to']) {
    $(id).addEventListener('keydown', event => {
      if (event.key !== 'Enter' || event.isComposing || event.target.type === 'date') return;
      event.preventDefault();
      $('opt-find').click();
    });
  }

  $('option-form').onsubmit = event => {
    event.preventDefault();
    if (busy || $('opt-preview').disabled) return;
    reset();
    execute(async request => {
      const result = await request('preview', {...query(), expiries: expiries(),
        chains: chains.map(c => c.snapshot), right: $('opt-right').value,
        low: $('opt-low').value, high: $('opt-high').value});
      plan = result.plan;
      status.textContent = '';
      const seconds = result.minimum_spacing_seconds;
      $('opt-progress').hidden = true;
      const details = [
        ['Contracts', result.contracts], ['Daily requests', result.requests],
        ['Estimated size', Math.ceil(result.estimated_bytes / 1024) + ' KiB'],
        ['Minimum time', Math.floor(seconds / 60) + 'm ' + seconds % 60 + 's plus network time and retries']
      ];
      renderRows('opt-estimate', details);
      const table = document.createElement('table');
      const caption = document.createElement('caption');
      caption.textContent = 'Selected option contracts';
      const body = document.createElement('tbody');
      for (const ticker of unique(result.tasks.map(t => t.ticker))) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.textContent = ticker;
        row.append(cell);
        body.append(row);
      }
      table.append(caption, body);
      $('opt-selection').replaceChildren(table);
      $('opt-review').hidden = false;
      requestAnimationFrame(() => $('opt-download').focus());
    });
  };

  function renderRows(id, details) {
      $(id).replaceChildren(...details.map(([label, value]) => {
        const row = document.createElement('tr');
        const heading = document.createElement('th');
        heading.scope = 'row';
        heading.textContent = label;
        const cell = document.createElement('td');
        cell.textContent = value;
        row.append(heading, cell);
        return row;
      }));
  }

  async function download(request) {
    if (!job) {
      const result = await request('start', {plan});
      job = result.job;
      $('opt-review').hidden = true;
      controls();
    }
    downloadStatus.hidden = false;
    downloadStatus.textContent = 'Downloading daily options…';
    while (!pause) {
      const result = await request('step', {job});
      downloadStatus.textContent = result.completed + ' of ' + result.total + ' contract days checked.';
      if (result.status === 'complete') {
        $('opt-open').href = '#saved/options/' + job;
        $('opt-open').hidden = false;
        job = plan = null;
        $('opt-open').focus();
        return;
      }
      if (result.status === 'incomplete') {
        throw Error('Download stopped (' + result.failures.join(', ') + '). Check access and resume.');
      }
    }
    downloadStatus.textContent += ' Paused.';
  }

  $('opt-download').onclick = $('opt-resume').onclick = () => execute(download);
  $('opt-pause').onclick = () => {
    pause = true;
    downloadStatus.textContent = 'Pausing after this request…';
  };
  $('opt-cancel').onclick = () => execute(async request => {
    await request('cancel', {job});
    reset();
    downloadStatus.hidden = false;
    downloadStatus.textContent = 'Cancelled. Completed requests are available in Saved data.';
  });

  function button(text, action) {
    const control = document.createElement('button');
    control.type = 'button';
    control.className = 'secondary';
    control.textContent = text;
    control.onclick = action;
    return control;
  }

  function resume(item) {
    location.hash = '#new';
    if ($('builder').hidden) {
      $('key').focus();
      announce('Connect and choose Resume in Saved data.');
      return;
    }
    reset();
    $('asset-type').value = 'options';
    mode();
    job = item.job;
    execute(download);
  }

  const panel = $('health-panel');
  let healthRevision = 0;

  function inspectRow(row) {
    const reasons = {
      observed: 'A daily trade bar was returned.',
      empty: 'The request succeeded with no bar. Trading activity is unknown.',
      denied: 'Access was denied. Check provider entitlements.',
      interrupted: 'Acquisition stopped before completion. Inspect the saved job.',
      incomplete: 'Completion is unknown. Inspect the original job.',
      failed: 'The request failed. Review the attempt before resuming the job.',
      'never attempted': 'No attempt was recorded. Check the saved job controls.',
      unknown: 'No request evidence was supplied. Check the source file.',
      excluded: 'This row is outside the selected scope.'
    };
    $('health-detail-title').textContent = [row.underlying, row.session, row.strike, row.side].join(' · ');
    $('health-reason').textContent = [reasons[row.outcome], ...row.issues].join(' ');
    const fields = $('health-fields');
    fields.replaceChildren();
    const bar = row.bar;
    for (const [label, value] of [
      ['Expiry',row.expiry], ['Close (USD)',bar?.close], ['Open / high / low',bar && [bar.open,bar.high,bar.low].join(' / ')],
      ['Volume',bar?.volume], ['Price source',bar?.source_ref], ['Snapshot',bar?.snapshot],
      ['Listing',row.listing], ['Request',row.request], ['Attempt',row.attempt],
      ['Retrieved',row.retrieved], ['Contract ID',row.contract], ['Adjustments',row.adjustments.join(', ') || null]
    ]) {
      const term = document.createElement('dt'), detail = document.createElement('dd');
      term.textContent = label;
      detail.textContent = value ?? 'Unavailable';
      fields.append(term,detail);
    }
    $('health-evidence').showModal();
  }

  function displayHealth(report) {
    const fraction = value => report.selected == null ? (value ?? 'unknown') : value + '/' + report.selected;
    $('health-counts').textContent = [
      report.listings ? report.listings + ' dated listings' : 'Listing evidence unavailable', 'Successful requests ' + fraction(report.successful),
      'Prices ' + fraction(report.prices), report.selected == null ? 'Expected coverage unknown' : report.selected + ' selected'
    ].join(' · ');
    const outcomes = Object.entries(report.outcomes).map(([name,count]) => count + ' ' + name);
    $('health-scope').textContent = [outcomes.join(' · '), report.discovery, report.underlying,
      ...report.findings.map(f => f.join(' · '))].join('. ');
    const filters = $('health-filters');
    filters.replaceChildren();
    let page = 0;
    function render() {
      const active = [...filters.querySelectorAll('select')].filter(select => select.value)
        .map(select => [select.name,select.value]);
      const matches = active.length ? report.rows.filter(row =>
        active.every(([field,value]) => row[field] === value)) : report.rows;
      const start = page * 50;
      $('health-matches').textContent = matches.length ? (start+1) + '–' + Math.min(start+50,matches.length) +
        ' of ' + matches.length + ' matching contract-days' : 'No matching contract-days';
      $('health-prev').disabled = !page;
      $('health-next').disabled = start+50 >= matches.length;
      const body = $('health-body');
      body.replaceChildren();
      for (const row of matches.slice(start,start+50)) {
        const tr = body.insertRow();
        for (const value of [row.session,row.underlying,row.expiry,row.strike,row.side,row.bar?.close ?? '—']) {
          tr.insertCell().textContent = value;
        }
        const control = button(row.outcome, () => inspectRow(row));
        control.setAttribute('aria-label', [row.outcome,row.session,row.underlying,row.expiry,row.strike,row.side].join(' '));
        tr.insertCell(0).append(control);
        tr.insertCell().textContent = [...row.issues, ...row.adjustments].join(' · ') || '—';
      }
    }
    for (const field of ['session','expiry','strike','outcome']) {
      const label = document.createElement('label'), select = document.createElement('select');
      select.name = field;
      label.textContent = field[0].toUpperCase() + field.slice(1);
      select.add(new Option('All',''));
      const values = unique(report.rows.map(row => row[field]));
      if (field === 'strike') values.sort((a,b) => Number(a)-Number(b));
      for (const value of values) select.add(new Option(value,value));
      select.onchange = () => { page = 0; render(); };
      label.append(select);
      filters.append(label);
    }
    $('health-prev').onclick = () => { page--; render(); };
    $('health-next').onclick = () => { page++; render(); };
    render();
    const rejected = $('health-rejected'), list = rejected.querySelector('ol'), more = rejected.querySelector('button');
    rejected.hidden = !report.rejected.length;
    rejected.querySelector('summary').textContent = report.rejected.length + ' excluded source records';
    list.replaceChildren();
    more.onclick = () => {
      for (const item of report.rejected.slice(list.childElementCount,list.childElementCount+50)) {
        const li = document.createElement('li');
        li.textContent = item.source_ref + ' · ' + item.reason;
        list.append(li);
      }
      more.hidden = list.childElementCount >= report.rejected.length;
    };
    more.onclick();
  }

  function healthButton(id) {
    const control = button('Health', async () => {
      const revision = ++healthRevision;
      panel.hidden = false;
      $('health-title').textContent = 'Data Health · ' + id.slice(0,8);
      $('health-title').focus();
      panel.scrollIntoView({block:'start'});
      $('health-counts').textContent = 'Checking saved evidence…';
      $('health-scope').textContent = '';
      $('health-filters').replaceChildren();
      $('health-body').replaceChildren();
      $('health-matches').textContent = '';
      $('health-rejected').hidden = true;
      $('health-prev').disabled = $('health-next').disabled = true;
      $('health-close').onclick = () => { ++healthRevision; panel.hidden = true; control.focus(); };
      try {
        const result = await api('health', {id});
        if (revision === healthRevision) displayHealth(result);
      } catch {
        if (revision === healthRevision) $('health-counts').textContent = 'Could not verify the saved evidence.';
      }
    });
    control.setAttribute('aria-label', 'Health for ' + id.slice(0,8));
    return control;
  }

  const imports = $('import-rows');
  if (imports) {
    new MutationObserver(() => {
      for (const row of imports.rows) {
        if (row.dataset.importId && !row.dataset.health) {
          row.cells[0].append(' ', healthButton(row.dataset.importId));
          row.dataset.health = 'ready';
        }
      }
    }).observe(imports, {childList:true});
  }
  window.addEventListener('hashchange', () => { ++healthRevision; panel.hidden = true; });

  const baseline = $('compare-base'), candidate = $('compare-next');
  let comparisonRevision = 0;
  function resetComparison() {
    comparisonRevision++;
    $('compare-results').hidden = $('compare-open').hidden = true;
    $('compare-open').onclick = null;
    $('compare-rows').replaceChildren();
    $('compare-scope').textContent = '';
    $('compare-check').disabled = !baseline.value || !candidate.value || baseline.value === candidate.value;
    $('replay-check').disabled = !baseline.value || !candidate.value || !$('replay-file').files.length;
  }
  function comparisonChoices() {
    const rows = [...document.querySelectorAll('[data-import-id], [data-option-job]')];
    const choices = rows.map(row => {
      const id = row.dataset.importId || row.dataset.optionJob;
      const name = row.cells[0].firstElementChild.textContent;
      const label = row.dataset.optionJob ? name + ' · ' + id.slice(0,8) : name;
      return {id, label, dates:row.cells[1].textContent};
    });
    const previous = [baseline.value,candidate.value];
    for (const [index, select] of [baseline,candidate].entries()) {
      select.replaceChildren(...choices.map(item => Object.assign(new Option(item.label,item.id), {title:item.dates})));
      const example = choices.find(item => item.label.startsWith(index ? 'SYNTHETIC B ' : 'SYNTHETIC A '));
      select.value = choices.find(item => item.id === previous[index])?.id ||
        example?.id || choices[index]?.id || choices[0]?.id || '';
    }
    if (previous[0] !== baseline.value || previous[1] !== candidate.value) resetComparison();
    if (!choices.length) $('compare-scope').textContent = 'Save options datasets or try the offline example.';
    if (choices.length === 1) $('compare-scope').textContent =
      'Replay a recipe that uses this dataset twice, or save a second dataset to compare.';
  }
  const observer = new MutationObserver(comparisonChoices);
  for (const body of [imports, $('opt-saved')]) observer.observe(body, {childList:true});
  baseline.onchange = candidate.onchange = resetComparison;
  window.addEventListener('hashchange', resetComparison);

  function inspectDifference(row) {
    $('compare-name').textContent = [row.symbol, row.session, row.strike, row.side, 'exp.', row.expiry].join(' ');
    $('compare-reason').textContent = [row.status, row.reason].filter(Boolean).join(' · ');
    const fields = $('compare-fields');
    fields.replaceChildren();
    function add(title, values) {
      const tr = fields.insertRow();
      const heading = document.createElement('th');
      heading.scope = 'row';
      heading.textContent = title;
      tr.append(heading);
      for (const value of values) tr.insertCell().textContent = value ?? '—';
    }
    for (const field of ['open','high','low','close','volume']) {
      add(field === 'volume' ? 'Volume (contracts)' : field + ' ($)', row.bars.map(bar => bar?.[field]));
    }
    add('Listing',row.listing.map(value => value ? 'Present' : 'Unknown'));
    add('Request',row.coverage);
    add('Source',row.sources);
    $('compare-detail').showModal();
  }

  function exportChoices(report) {
    const revision = comparisonRevision;
    const status = $('export-status');
    status.textContent = '';
    $('compare-preview').textContent = 'Private reports · All ' + report.rows.length +
      ' rows, including contract details, available prices, request outcomes and source references. The display filter applies only on screen.';
    const zips = $('compare-zips');
    zips.replaceChildren();
    let unfinished = false;
    report.datasets.forEach((id,index) => {
      if (!/^[a-f0-9]{32}$/.test(id)) return;
      if (report.job_states[index] !== 'complete') {
        unfinished = true;
        return;
      }
      const link = document.createElement('a');
      link.href = '/api/v1/options/' + id + '/parquet';
      link.textContent = (index ? 'Candidate' : 'Baseline') + ' ZIP';
      link.className = 'button-link secondary';
      zips.append(link);
    });
    $('compare-private').textContent = unfinished ?
      'Finish incomplete jobs and check overlap again to enable their ZIPs and the recipe.' : zips.children.length ?
      'Private data · Completed jobs export as Parquet ZIPs with observations and audit evidence. Keep the original files for imported inputs.' :
      'Private data · Keep your original CSVs or ZIPs separately. Recreate built-in examples from Import.';
    for (const format of ['json','html','recipe']) {
      const control = $('export-'+format);
      control.disabled = format === 'recipe' && unfinished;
      control.onclick = async () => {
        control.disabled = true;
        status.textContent = 'Preparing download…';
        try {
          const content = format === 'json' ? report : (await api('comparison-export', {
            baseline:report.datasets[0], candidate:report.datasets[1], revision:report.revision, format
          })).content;
          if (revision !== comparisonRevision) return;
          const html = format === 'html';
          const blob = new Blob([html ? content : JSON.stringify(content,null,2)], {
            type:html ? 'text/html;charset=utf-8' : 'application/json'
          });
          const link = document.createElement('a');
          link.download = format === 'recipe' ? 'openmarketkit-recipe.json' : 'private-comparison.'+format;
          link.href = URL.createObjectURL(blob);
          link.click();
          setTimeout(() => URL.revokeObjectURL(link.href), 30000);
          status.textContent = 'Download requested · ' + link.download;
        } catch (error) {
          if (revision === comparisonRevision) status.textContent = error.code === 'STALE' ?
            error.message : 'Verify the original files and finish any incomplete jobs before exporting.';
        } finally { if (revision === comparisonRevision) control.disabled = false; }
      };
    }
  }

  function showDifferences(report) {
    exportChoices(report);
    const filter = $('compare-filter');
    $('compare-results').hidden = false;
    $('compare-title').focus();
    $('compare-counts').textContent = Object.entries(report.counts).filter(([,n]) => n)
      .map(([name,n]) => name + ' ' + n).join(' · ');
    const meta = $('compare-meta');
    meta.replaceChildren();
    for (const [name, values] of Object.entries(report.metadata)) {
      const term = document.createElement('dt'), detail = document.createElement('dd');
      term.textContent = name.replaceAll('_',' ');
      detail.textContent = values.map(value => value == null ? 'Unspecified' : typeof value === 'string' ? value : JSON.stringify(value)).join(' → ');
      meta.append(term,detail);
    }
    const changed = (row,key) => !row[key].includes(null) && row[key][0] !== row[key][1];
    const groups = new Map([
      ['Differences', r => !['Unchanged','Unpriced'].includes(r.status) || changed(r,'coverage') || changed(r,'listing')],
      ['All rows', () => true],
      ['Listing changes', r => changed(r,'listing')],
      ['Coverage changes', r => changed(r,'coverage')]
    ]);
    for (const name of unique(report.rows.map(row => row.status))) groups.set(name,r => r.status === name);
    filter.replaceChildren(...Array.from(groups.keys(),name => new Option(name,name)));
    let offset = 0;
    function draw() {
      const rows = report.rows.filter(groups.get(filter.value));
      const body = $('compare-rows');
      body.replaceChildren();
      for (const row of rows.slice(offset,offset+50)) {
        const tr = body.insertRow();
        const finding = button(row.status, () => inspectDifference(row));
        tr.insertCell().append(finding);
        tr.insertCell().textContent = row.session;
        tr.insertCell().textContent = [row.symbol,row.strike,row.side,'·',row.expiry].join(' ');
        tr.cells[1].id = 'session-' + tr.sectionRowIndex;
        tr.cells[2].id = 'contract-' + tr.sectionRowIndex;
        finding.setAttribute('aria-describedby', tr.cells[1].id + ' ' + tr.cells[2].id);
        const blocked = ['Ambiguous','Incompatible','Unresolved'].includes(row.status);
        for (const bar of row.bars) tr.insertCell().textContent = blocked ? 'Withheld' : bar?.close ?? '—';
        tr.insertCell().textContent = row.coverage.map(x => x ?? '—').join(' → ');
      }
      body.closest('.scroll').scrollTo({top:0,left:0,behavior:'instant'});
      $('compare-page').textContent = rows.length ? (offset+1)+'–'+Math.min(offset+50,rows.length)+' of '+rows.length : 'No matching differences';
      $('compare-prev').disabled = offset === 0;
      $('compare-more').disabled = offset+50 >= rows.length;
    }
    filter.onchange = () => { offset = 0; draw(); };
    function turnPage(step) {
      offset += step;
      draw();
      $('compare-rows').closest('.scroll').focus();
    }
    $('compare-prev').onclick = () => turnPage(-50);
    $('compare-more').onclick = () => turnPage(50);
    draw();
  }

  $('replay-file').onchange = resetComparison;
  $('replay-check').onclick = () => checkComparison($('replay-file').files[0]);
  $('compare-check').onclick = () => checkComparison();
  async function checkComparison(file) {
    resetComparison();
    const current = comparisonRevision;
    const message = $('compare-scope');
    message.textContent = 'Verifying saved inputs…';
    try {
      const request = {baseline:baseline.value,candidate:candidate.value};
      if (file) {
        if (file.size > 4096) {
          message.textContent = 'Choose a comparison recipe up to 4 KiB.';
          return;
        }
        request.recipe = await file.text();
        if (current !== comparisonRevision) return;
      }
      const report = await api(file ? 'comparison-replay' : 'compare', request);
      if (current !== comparisonRevision) return;
      const filters = report.metadata.filters;
      const notes = [report.overlap+' shared contract-days · '+report.totals[0]+' baseline · '+report.totals[1]+' candidate'];
      if (JSON.stringify(filters[0]) !== JSON.stringify(filters[1])) notes.push('Selection filters differ');
      if (report.rejections.some(Boolean)) notes.push('Rejected rows excluded: '+report.rejections.join(' / '));
      if (report.counts.Unresolved) notes.push('Unresolved contract terms or adjustments prevent price comparisons');
      if (report.counts.Incompatible) notes.push('Incompatible evidence excluded');
      if (file) notes.unshift('Replay verified · Inputs, rules and findings match');
      message.textContent = notes.join('. ');
      $('compare-open').hidden = false;
      $('compare-open').onclick = () => {
        $('compare-open').hidden = true;
        showDifferences(report);
      };
    } catch (error) {
      if (current === comparisonRevision) message.textContent = error.code === 'REPLAY_MISMATCH' ?
        error.message : 'Could not verify both datasets. Reopen each in Data Health and retry.';
    }
  }

  async function refresh() {
    const current = ++libraryRevision;
    try {
      const {items} = await api('library');
      if (current !== libraryRevision) return;
      const ticker = $('library-filter').value.trim().toUpperCase();
      const coverage = $('library-coverage').value;
      const body = $('opt-saved');
      body.replaceChildren();
      for (const item of items) {
        if (item.unavailable) {
          body.insertRow().insertCell().textContent = 'Unavailable options dataset';
          continue;
        }
        const outcome = item.bars === item.total ? 'complete' : item.bars ? 'partial' : 'empty';
        if (!item.symbols.some(s => s.includes(ticker)) || $('library-basis').value === 'split-adjusted' ||
            (coverage && coverage !== outcome)) continue;
        const row = body.insertRow();
        const link = document.createElement('a');
        row.dataset.optionJob = item.job;
        link.href = '#saved/options/' + item.job;
        link.textContent = item.symbols.join(', ') + ' · Options';
        row.insertCell().append(link, ' ', healthButton(item.job));
        renderDateRange(row.insertCell(), item.start, item.end);
        row.insertCell().textContent = item.contracts;
        row.insertCell().textContent = item.bars + ' / ' + item.total;
        row.insertCell().textContent = item.status + ' · ' + outcome + ' pricing';
        row.insertCell().textContent = new Date(item.updated).toLocaleString();
        const progress = row.insertCell();
        progress.textContent = item.completed + ' / ' + item.total + ' ';
        if (['paused', 'incomplete'].includes(item.status)) {
          const action = button('Resume', () => resume(item));
          action.disabled = busy;
          progress.append(action);
        }
      }
      $('opt-library').hidden = $('stock-heading').hidden = !body.rows.length;
      if (body.rows.length && $('library-status').textContent === 'No saved downloads yet.') {
        $('library-status').textContent = 'No saved stock or ETF downloads yet.';
      }
    } catch {
      $('opt-library-error').textContent = 'Could not load saved options.';
    }
  }

  $('library-controls').addEventListener('submit', refresh);
  $('library-clear').addEventListener('click', refresh);

  const canvas = $('opt-chart');
  let chartRows = [];
  function drawChart() {
    const width = canvas.clientWidth;
    if (!width) return;
    const rows = chartRows;
    const values = rows.filter(r => r.close != null).map(r => Number(r.close));
    if (!values.length) return;
    const min = Math.min(...values), max = Math.max(...values);
    const ctx = canvas.getContext('2d');
    const style = getComputedStyle(canvas);
    // Match the backing bitmap to the displayed size so text stays legible at narrow widths.
    canvas.width = Math.round(width * devicePixelRatio);
    canvas.height = Math.round(canvas.clientHeight * devicePixelRatio);
    ctx.scale(devicePixelRatio, devicePixelRatio);
    ctx.fillStyle = style.color;
    ctx.font = '15px system-ui';
    ctx.fillText(price(max), 8, 26);
    if (min !== max) ctx.fillText(price(min), 8, 158);
    const inset = Math.min(width / 2, Math.max(ctx.measureText(price(max)).width,
      ctx.measureText(price(min)).width) + 20);
    ctx.fillText(rows[0].session, 8, 188);
    if (rows.length > 1) {
      ctx.textAlign = 'right';
      ctx.fillText(rows.at(-1).session, width - 8, 188);
    }
    ctx.strokeStyle = ctx.fillStyle = style.getPropertyValue('--accent').trim();
    ctx.lineWidth = 3;
    let last;
    rows.forEach((r, i) => {
      if (r.close == null) { last = null; return; }
      const x = rows.length === 1 ? width / 2 : inset + (width - inset - 12) * i / (rows.length - 1);
      const y = min === max ? 90 : 155 - 130 * (Number(r.close) - min) / (max - min);
      ctx.beginPath();
      if (last) { ctx.moveTo(...last); ctx.lineTo(x, y); ctx.stroke(); }
      ctx.beginPath();
      ctx.arc(x, y, 4, 0, 2 * Math.PI);
      ctx.fill();
      last = [x, y];
    });
  }

  new ResizeObserver(drawChart).observe(canvas);
  new MutationObserver(drawChart).observe(document.documentElement, {attributeFilter:['data-theme']});

  function detail(selected) {
    const rows = history.filter(r => r.contract_id === selected.contract_id);
    $('opt-contract').textContent = selected.ticker;
    $('opt-terms').textContent = [selected.right, price(selected.strike) + ' strike', 'Expires ' +
      selected.expiry, selected.style, selected.shares && selected.shares + ' shares per contract'].filter(Boolean).join(' · ');
    $('opt-history').replaceChildren();
    for (const row of rows) {
      const tr = $('opt-history').insertRow();
      for (const value of [row.session, price(row.close), row.volume ?? '—', row.status.replaceAll('_', ' ')]) {
        tr.insertCell().textContent = value;
      }
    }
    $('opt-contract-no-bar').hidden = !rows.some(row => row.status === 'no_bar_returned');
    $('opt-detail').hidden = false;
    chartRows = rows;
    canvas.hidden = !rows.some(row => row.close != null);
    drawChart();
    $('opt-contract').focus();
  }

  function chain() {
    $('opt-detail').hidden = true;
    const rows = history.filter(r => r.session === $('opt-session').value && r.expiry === $('opt-term').value);
    const strikes = new Map();
    for (const r of rows) {
      const key = r.symbol + ' ' + Number(r.strike);
      if (!strikes.has(key)) strikes.set(key, {strike: r.strike, symbol: r.symbol, call: [], put: []});
      strikes.get(key)[r.right].push(r);
    }
    $('opt-strikes').replaceChildren();
    for (const group of [...strikes.values()].sort((a,b) => a.strike - b.strike)) {
      const tr = $('opt-strikes').insertRow();
      for (const side of ['call', 'put']) {
        if (side === 'put') tr.insertCell().textContent = group.symbol + ' ' + price(group.strike);
        const close = tr.insertCell(), volume = tr.insertCell();
        if (!group[side].length) close.textContent = volume.textContent = '—';
        for (const row of group[side]) {
          const label = row.status === 'no_bar_returned' ? 'No bar' : row.status.replaceAll('_', ' ');
          const control = button(row.close == null ? label : price(row.close), () => detail(row));
          control.setAttribute('aria-label', row.ticker + ' · ' + control.textContent);
          close.append(control);
          const value = document.createElement('div');
          value.textContent = row.volume ?? '—';
          volume.append(value);
        }
      }
    }
  }

  function sessionChanged() {
    const rows = history.filter(r => r.session === $('opt-session').value);
    const previous = $('opt-term').value;
    const terms = unique(rows.map(r => r.expiry));
    $('opt-term').replaceChildren(...terms.map(value => new Option(value, value)));
    if (terms.includes(previous)) $('opt-term').value = previous;
    chain();
  }
  $('opt-session').onchange = sessionChanged;
  $('opt-term').onchange = chain;

  async function route() {
    const current = ++revision;
    $('opt-explorer').hidden = true;
    $('opt-library-error').textContent = '';
    const id = /^#saved\/options\/([a-f0-9]{32})$/.exec(location.hash)?.[1];
    if (location.hash.startsWith('#saved')) refresh();
    if (location.hash === '#saved') $('library-catalog').open = true;
    if (!id) return;
    try {
      const item = await api(id);
      if (current !== revision) return;
      history = item.history;
      $('opt-export').hidden = item.status !== 'complete';
      $('opt-export').href = '/api/v1/options/' + id + '/parquet';
      $('library-catalog').open = false;
      $('opt-title').textContent = item.symbols.join(', ') + ' · Option chain';
      const missing = history.filter(row => row.status === 'no_bar_returned').length;
      const bars = item.bars + ' daily price ' + (item.bars === 1 ? 'bar' : 'bars') + ' returned';
      const finished = item.status === 'complete';
      const requests = item.total === 1 ? 'The price request finished.' : 'All ' + item.total + ' price requests finished.';
      $('opt-coverage').textContent = finished
        ? requests + (item.bars ? ' ' + bars + (missing ? ', ' + missing + ' with no bar.' : '.') : ' No daily price bars were returned.')
        : item.completed + ' of ' + item.total + ' price requests finished · ' + bars + ' · ' + item.status;
      $('opt-no-bar-note').hidden = !missing;
      $('opt-adjustments').textContent = 'Split reconciliation ' + item.adjustments.replaceAll('_', ' ');
      $('opt-session').replaceChildren(...unique(history.map(r => r.session)).map(value => new Option(value, value)));
      $('opt-underlying').onclick = () => {
        $('library-filter').value = item.symbols[0];
        $('library-basis').value = $('library-coverage').value = '';
        $('library-catalog').open = true;
        $('library-controls').requestSubmit();
        $('library-filter').focus();
      };
      sessionChanged();
      $('opt-explorer').hidden = false;
      $('opt-title').focus();
    } catch {
      if (current === revision) $('opt-library-error').textContent = 'Could not verify this options dataset.';
    }
  }

  window.addEventListener('hashchange', route);
  route();
})();
