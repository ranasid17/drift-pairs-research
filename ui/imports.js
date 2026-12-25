(() => {
  const form = $('import-form'), prices = $('import-prices'), listings = $('import-listings');
  const status = $('import-status'), save = $('import-save');
  const columns = 'underlying,session,expiration,right,strike';
  for (const [role, header] of [['prices', columns + ',open,high,low,close,volume'], ['listings', columns]]) {
    $(role + '-template').href = URL.createObjectURL(new Blob([header + '\n'], {type:'text/csv'}));
  }
  let review, pending;
  function reset() {
    pending?.abort();
    review = null;
    $('import-result').hidden = true;
    status.textContent = '';
    $('import-preview').disabled = false;
  }
  form.onchange = () => { if (review || pending) reset(); };
  $('import-clear').onclick = () => { reset(); prices.focus(); };

  function show(data, saved) {
    $('import-result').hidden = false;
    $('import-heading').textContent = (saved ? 'Saved · ' : 'Review · ') + (data.first ? data.first === data.last ? data.first : data.first + ' – ' + data.last : 'No valid rows');
    $('import-counts').textContent = data.prices + (data.prices === 1 ? ' price · ' : ' prices · ') + data.listings + (data.listings === 1 ? ' listing · ' : ' listings · ') +
      data.rejected.length + ' rejected · Expected coverage ' + (data.selected ?? 'unknown');
    const summary = $('example-summary');
    summary.textContent = '';
    if (data.outcomes) {
      const count = state => data.outcomes.filter(x => x === state).length;
      summary.textContent = data.source + ' · ' + (data.selected === null ? 'Prices alone cannot establish request coverage.' :
        (count('observed') + count('no_bar_returned')) + ' successful requests · ' +
        count('no_bar_returned') + ' empty · ' + count('not_entitled') + ' denied · ' +
        count('interrupted') + ' interrupted. B adds the missing put and revises the first call from $6.10 to $6.15.');
      const link = document.createElement('a');
      link.href = '#saved';
      link.textContent = 'View all three versions';
      summary.append(' ',link);
    }
    const body = $('import-sample');
    body.replaceChildren();
    for (const {key, bar} of data.sample) {
      const row = body.insertRow();
      for (const value of [key.underlying, key.session, key.expiration, key.right, key.strike,
          bar?.open, bar?.high, bar?.low, bar?.close, bar?.volume]) row.insertCell().textContent = value ?? '—';
    }
    $('import-extra').textContent = data.unsupported.length ? 'Ignored fields · ' + data.unsupported.map(x => x.join(' / ')).join(', ') : '';
    const errors = $('import-errors'), list = errors.querySelector('ol'), more = errors.querySelector('button');
    errors.hidden = !data.rejected.length;
    errors.open = !!data.rejected.length;
    errors.querySelector('summary').textContent = data.rejected.length + (data.rejected.length === 1 ? ' rejected row' : ' rejected rows');
    list.replaceChildren();
    function append() {
      for (const error of data.rejected.slice(list.childElementCount, list.childElementCount + 50)) {
        const item = document.createElement('li');
        item.textContent = error.source_ref + ' · ' + error.reason;
        list.append(item);
      }
      more.hidden = list.childElementCount >= data.rejected.length;
    }
    more.onclick = append;
    append();
    save.hidden = saved;
    save.disabled = !data.prices && data.source === 'csv';
    $('import-clear').textContent = saved ? 'Close' : 'Discard preview';
    $('import-heading').focus();
  }

  $('open-example').onclick = async () => {
    reset();
    $('open-example').disabled = true;
    try {
      const data = await importRequest('example');
      show(data, true);
    } catch (error) { status.textContent = error.message; }
    finally { $('open-example').disabled = false; }
  };

  form.onsubmit = async event => {
    event.preventDefault();
    reset();
    const file = prices.files[0], extra = listings.files[0], zip = /\.zip$/i.test(file.name);
    if (!file.size || (extra && (!extra.size || zip)) || file.size + (extra?.size || 0) > (zip ? 64 : 12) * 1048576) {
      status.textContent = 'Check file sizes. Choose a ZIP alone or CSV files together.';
      return;
    }
    const headers = {'Content-Type':'application/octet-stream', 'X-Price-Bytes':String(file.size),
      'X-Import-Kind':zip ? 'bundle' : 'csv'};
    const body = new Blob(extra ? [file,extra] : [file]);
    pending = new AbortController();
    const {signal} = pending;
    status.textContent = 'Checking files…';
    $('import-preview').disabled = true;
    try {
      const data = await importRequest('preview', headers, body, signal);
      if (signal.aborted) return;
      review = {headers:{...headers,'X-Review':data.review,'X-Expires':String(data.expires)}, body};
      status.textContent = 'Review before saving. Originals stay in this workspace.';
      show(data, false);
    } catch (error) {
      if (!signal.aborted) status.textContent = error.message;
    } finally {
      if (!signal.aborted) $('import-preview').disabled = false;
    }
  };

  save.onclick = async () => {
    if (!review) return;
    const current = review;
    save.disabled = true;
    status.textContent = 'Saving…';
    try {
      await importRequest('save', current.headers, current.body);
      if (current !== review) return;
      reset();
      form.reset();
      location.hash = '#saved';
    } catch (error) {
      if (current === review) { status.textContent = error.message; save.disabled = false; }
    }
  };

  async function refresh() {
    if (location.hash !== '#saved') return;
    const message = $('import-library-error');
    message.textContent = '';
    try {
      const records = await importRequest('list');
      const body = $('import-rows');
      body.replaceChildren();
      $('import-library').hidden = !records.length;
      for (const item of records) {
        const row = body.insertRow(), button = document.createElement('button');
        button.className = 'secondary';
        button.textContent = item.source.toUpperCase() + ' · ' + item.id.slice(0,8);
        button.onclick = async () => {
          try {
            reset();
            const data = await importRequest('open', {'X-Dataset':item.id});
            location.hash = '#import';
            show(data, true);
          } catch (error) { message.textContent = error.message; }
        };
        row.insertCell().append(button);
        renderDateRange(row.insertCell(), item.first, item.last);
        row.insertCell().textContent = item.prices;
        row.insertCell().textContent = new Date(item.saved).toLocaleString();
        row.dataset.importId = item.id;
      }
    } catch (error) { message.textContent = error.message; }
  }
  window.addEventListener('workspace-ready', refresh);
  window.addEventListener('hashchange', refresh);
})();
