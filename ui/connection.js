(() => {
  const key = $('key');
  const ticker = $('symbol-input');
  let session, revision = 0, expiry, previewExpiry, previewId, jobId, submissionKey, pollTimer;

  function clearReview() {
    clearTimeout(previewExpiry);
    previewId = null;
    $('review').hidden = true;
    $('instrument').textContent = '';
    $('request-error').textContent = '';
    for (const field of [ticker, $('from'), $('to')]) field.removeAttribute('aria-invalid');
  }

  function mask(visible) {
    key.type = visible ? 'text' : 'password';
    $('reveal').textContent = visible ? 'Hide' : 'Show';
    $('reveal').setAttribute('aria-label', $('reveal').textContent + ' API key');
  }

  function present(online) {
    key.value = '';
    key.removeAttribute('aria-invalid');
    mask(false);
    $('builder').hidden = !online;
    window.dispatchEvent(new CustomEvent('drift-connection', {detail: online}));
    $('auth').hidden = online;
    $('connection-panel').open = !online;
    $('disconnect').hidden = !online;
    $('state').classList.toggle('online', online);
    $('state').textContent = online ? 'Connected' : 'Disconnected';
    $('notice').textContent = online
      ? 'Reference access verified. Historical coverage depends on your plan. Disconnect to clear the session key.'
      : session.fixture ? 'Use demo-connect to try a successful connection.'
      : 'OpenMarketKit keeps your key in server memory until disconnect, 30 minutes of inactivity or shutdown. Connect checks the AAPL reference record.';
    clearReview();
  }

  function problem(id, message, field) {
    $(id).textContent = message;
    if (field) field.setAttribute('aria-invalid', 'true');
    const target = field || $(id);
    if (target.getClientRects().length) target.focus();
    else announce(message);
  }

  async function api(path, data, headers = {}) {
    const options = data === undefined ? {headers} : {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token},
      body: JSON.stringify(data)
    };
    if (path.startsWith('jobs')) options.signal = AbortSignal.timeout(10000);
    const response = await fetch('/api/v1/' + path, options);
    const result = await response.json();
    if (!response.ok) throw {...result.error, status: response.status};
    return result;
  }

  window.importRequest = async (path, headers, body, signal) => {
    const response = await fetch('/api/v1/imports/' + path, {
      method: 'POST', headers: {...headers, 'X-CSRF-Token': session.csrf_token}, body, signal
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error.message);
    return result;
  };

  window.optionsApi = (path, body) => api('options/' + path, body);

  window.removeSavedDataset = async id => {
    const response = await fetch('/api/v1/datasets/' + id, {
      method: 'DELETE',
      headers: {'X-CSRF-Token': session.csrf_token, 'X-Confirm-Dataset': id},
    });
    if (!response.ok) throw new Error('Removal failed.');
    if (!$('download-result').hidden && $('open-result').hash === '#saved/' + id) {
      activity('Removed from Saved data', 'Local download files were retained.');
    }
  };

  async function checkSession() {
    const current = revision;
    try {
      const status = await api('session/status');
      if (current !== revision) return;
      if (previewId && previewId !== status.preview_id) clearReview();
      if (status.connected) return armExpiry(status.idle_remaining);
    } catch {
      if (current !== revision) return;
    }
    await bootstrap(true);
  }

  function armExpiry(seconds = session.idle_seconds) {
    clearTimeout(expiry);
    expiry = setTimeout(checkSession, seconds * 1000 + 200);
  }

  async function bootstrap(expired = false) {
    const current = ++revision;
    ++generation;
    clearTimeout(pollTimer);
    try {
      const info = await api('session/bootstrap');
      if (current !== revision) return;
      session = info;
      $('import-preview').disabled = $('open-example').disabled = false;
      window.dispatchEvent(new Event('workspace-ready'));
      $('fixture').hidden = !info.fixture;
      $('key-label').textContent = info.fixture ? 'Demo key' : 'Massive API key';
      $('from').value ||= info.dates.start;
      $('to').value ||= info.dates.end;
      $('submit-key').disabled = false;
      const wasInConnection = $('connection-panel').contains(document.activeElement);
      const wasInBuilder = $('builder').contains(document.activeElement);
      $('auth-error').textContent = '';
      present(info.connected);
      if (expired && !info.connected) {
        const message = 'Session expired. Connect again to continue.';
        $('auth-error').textContent = message;
        announce(message);
        if (wasInConnection || wasInBuilder) key.focus();
      }
      if (info.connected) armExpiry();
      await discover();
    } catch {
      if (jobId || pendingKey) recover();
      $('state').textContent = 'Unavailable';
      problem('auth-error', 'Session unavailable. Check for another active browser session and reload.');
    }
  }

  key.oninput = () => {
    key.removeAttribute('aria-invalid');
    $('auth-error').textContent = '';
  };

  $('reveal').onclick = () => mask(key.type === 'password');
  $('auth').onsubmit = async event => {
    event.preventDefault();
    if ($('submit-key').disabled) return;
    const current = ++revision;
    $('auth-error').textContent = '';
    $('state').textContent = 'Connecting…';
    announce('Connecting to Massive.');
    $('submit-key').disabled = true;
    $('connection-panel').querySelector('summary').focus();
    $('auth').hidden = true;
    $('disconnect').hidden = false;
    const check = api('session/connect', {api_key: key.value});
    key.value = '';
    mask(false);
    try {
      await check;
      if (current !== revision) return;
      present(true);
      armExpiry();
      renderRecovery();
      announce('Connected to Massive.');
      const target = resumeTarget && $(resumeTarget) || ticker;
      if ($('page-new').contains(document.activeElement)) target.focus();
      resumeTarget = null;
    } catch (error) {
      if (current !== revision) return;
      if (error?.code === 'INVALID_SESSION') return bootstrap(true);
      present(false);
      problem('auth-error', error?.code ? error.message : 'Connection failed. Check the service and retry.',
        error?.status === 400 || error?.status === 401 || error?.status === 403 ? key : null);
    } finally {
      $('submit-key').disabled = false;
    }
  };

  $('disconnect').onclick = async () => {
    ++revision;
    clearTimeout(expiry);
    $('disconnect').disabled = true;
    try {
      const result = await api('session/disconnect', {});
      await bootstrap();
      if (result.state === 'disconnecting') $('notice').textContent += ' The in-flight request is finishing.';
      announce('Disconnected from Massive.');
      key.focus();
    } catch (error) {
      if (error?.code === 'INVALID_SESSION') return bootstrap(true);
      problem('auth-error', 'Disconnect could not be confirmed. Retry or stop the local service.');
    } finally {
      $('disconnect').disabled = false;
    }
  };

  let parentId;
  window.prepareUpdate = selected => {
    ++revision;
    clearReview();
    $('asset-type').value = 'stock';
    $('asset-type').dispatchEvent(new Event('change'));
    parentId = selected?.id;
    $('update-mode').hidden = !selected;
    ticker.disabled = $('from').disabled = $('download-basis').disabled = Boolean(selected);
    $('resolve').hidden = Boolean(selected);
    if (selected) {
      ticker.value = selected.ticker;
      $('from').value = selected.start;
      $('to').value = session.dates.end;
      $('download-basis').value = selected.adjusted ? 'split' : 'raw';
      $('update-note').textContent = 'Saved through ' + selected.end + '. Choose a later end date. ' +
        (selected.adjusted ? 'A full refresh accounts for splits affecting earlier prices.' :
          'Only dates after the saved range will be requested.') + ' Both versions stay available.';
    }
    location.hash = '#new';
    requestAnimationFrame(() => ($('builder').hidden ? key : selected ? $('to') : ticker).focus());
  };
  $('exit-update').onclick = () => window.prepareUpdate();
  $('lookup').oninput = () => {
    ++revision;
    clearReview();
  };

  async function lookup(preview) {
    const current = ++revision;
    clearReview();
    const data = {ticker: ticker.value};
    if (preview) Object.assign(data, {start: $('from').value, end: $('to').value,
      adjusted: $('download-basis').value === 'split'});
    if (parentId && preview) data.parent_id = parentId;
    $('resolve').disabled = $('preview').disabled = true;
    $('instrument').textContent = 'Checking request…';
    armExpiry();
    try {
      const result = await api(preview ? 'downloads/preview' : 'instruments/resolve', data);
      if (current !== revision) return;
      ticker.value = result.ticker;
      $('instrument').textContent = result.note || [result.ticker, result.name, result.type, result.exchange, result.currency].join(' · ');
      if (preview) {
        previewId = result.preview_id;
        submissionKey = crypto.randomUUID();
        $('preview-ticker').textContent = result.ticker;
        renderDateRange($('period'), result.start, result.end);
        $('preview-format').textContent = 'Vendor daily bars · ' + priceBasisLabel(result.adjusted) + ' · Parquet';
        $('destination').textContent = result.destination;
        $('review').hidden = false;
        $('review').focus();
        previewExpiry = setTimeout(() => {
          const wasInPreview = $('review').contains(document.activeElement);
          clearReview();
          announce('Request preview expired. Review the request again.');
          if (wasInPreview) $('preview').focus();
        }, result.expires_in * 1000);
      }
    } catch (error) {
      if (current !== revision) return;
      clearReview();
      if (['INVALID_SESSION', 'CREDENTIAL_REQUIRED', 'CREDENTIAL_REJECTED'].includes(error?.code)) return bootstrap(true);
      const field = {INVALID_TICKER:ticker, INVALID_DATE:$('from'),
        REVERSED_DATES:$('to'), FUTURE_DATE:$('to')}[error?.code];
      problem('request-error', error?.code ? error.message : 'Request failed. Check the service and retry.', field);
    } finally {
      $('resolve').disabled = $('preview').disabled = false;
    }
  }
  const errors = {
    access_denied_unknown: 'Access denied. Check your subscription and requested dates.',
    entitlement_denied: 'Your subscription does not permit this request.',
    authentication_failed: 'The provider rejected the key. Reconnect and try again.',
    invalid_response: 'The provider returned invalid data. Try again later.',
    pagination_cycle: 'The provider returned an incomplete page chain. Try again later.',
    retry_exhausted: 'Provider retries were exhausted. Try again later.',
    deadline_exceeded: 'The download exceeded its time limit. Try again later.',
    ticker_not_found: 'Ticker not found.',
    unsupported_instrument: 'Unsupported instrument.',
    incomplete_refresh: 'The refresh omitted previously saved sessions. Check provider coverage and retry.',
    no_new_bars: 'No new bars returned. The original is still available.',
    publication_failed: 'The data could not be saved. Check workspace permissions.'
  };
  let generation = 0, interrupted = [], resumeTarget;

  const retryDelays = [1000, 2000, 4000, 8000];
  let failures = 0, pendingKey, cancelUnconfirmed = false;
  // Keep only opaque identifiers in this tab. A lost POST response may outlive a reload.
  try {
    const saved = JSON.parse(sessionStorage.getItem('drift-download'));
    if (/^[a-f0-9]{32}$/.test(saved?.id)) jobId = saved.id;
    if (/^[a-f0-9-]{36}$/.test(saved?.key)) pendingKey = saved.key;
  } catch { /* Session storage may be disabled. */ }

  function track(id, key) {
    jobId = id;
    pendingKey = key;
    try {
      if (id || key) sessionStorage.setItem('drift-download', JSON.stringify({id, key}));
      else sessionStorage.removeItem('drift-download');
    } catch { /* In-memory tracking still works. */ }
  }

  function describe({request}) {
    return request ? request.ticker + ' · ' + request.start + ' through ' + request.end +
      ' · Daily · ' + priceBasisLabel(request.adjusted) : 'Original request unavailable';
  }

  function progress({completed_pages: pages, observed_rows: rows}) {
    return pages + (pages === 1 ? ' page' : ' pages') + ' received · ' + rows + (rows === 1 ? ' row' : ' rows');
  }

  function renderRecovery() {
    $('recovery').hidden = !interrupted.length;
    $('interrupted').replaceChildren();
    for (const item of interrupted) {
      const card = document.createElement('article');
      const title = document.createElement('strong');
      title.textContent = describe(item);
      if (item.remaining) title.textContent += ' · Remaining tickers: ' +
        item.remaining.map(request => request?.ticker || 'Unknown').join(', ');
      const detail = document.createElement('p');
      detail.className = 'muted';
      detail.textContent = progress(item) + ' · Job ' + item.job_id.slice(0, 8);
      const action = document.createElement('button');
      action.id = 'resume-' + item.job_id;
      action.disabled = $('download').disabled;
      if (!item.request || item.invalid) {
        detail.textContent += ' · Checkpoint verification failed. Start a new request.';
        action.textContent = 'New request';
        action.onclick = () => ($('builder').hidden ? key : ticker).focus();
      } else {
        action.textContent = $('builder').hidden ? 'Connect to resume' : 'Resume';
        action.onclick = () => {
          if ($('builder').hidden) {
            resumeTarget = action.id;
            $('notice').textContent = 'Enter your key to reconnect, then select Resume.' +
              (session.fixture ? ' Use demo-connect.' : '');
            $('connection-panel').open = true;
            key.focus();
          } else startJob(item);
        };
      }
      card.append(title, detail, action);
      $('interrupted').append(card);
    }
  }

  function busy(value) {
    $('download').disabled = value;
    renderRecovery();
  }

  const checkStatus = document.createElement('button');
  checkStatus.id = 'check-status';
  checkStatus.textContent = 'Check status';
  checkStatus.hidden = true;
  $('cancel').before(checkStatus);

  let activityRequest = '', activityMessage = '';
  function detailRows(container, labels, text) {
    container.replaceChildren();
    if (!text) return;
    text.split(' · ').forEach((part, i) => {
      const row = document.createElement('tr');
      const heading = document.createElement('th');
      heading.scope = 'row';
      heading.textContent = labels[i] || 'Details';
      const value = document.createElement('td');
      value.textContent = part;
      row.append(heading, value);
      container.append(row);
    });
  }

  function activity(title, message, request = '', cancellable = false, spokenMessage = message) {
    $('batch-panel').hidden = true;
    $('cancel').textContent = 'Cancel download';
    const previousTitle = $('activity-title').textContent;
    const previousMessage = activityMessage;
    if (!cancellable && document.activeElement === $('cancel')) $('activity-title').focus();
    checkStatus.hidden = true;
    $('cancel').hidden = !cancellable;
    $('activity').hidden = false;
    $('activity-title').textContent = title;
    activityRequest = request;
    activityMessage = message;
    detailRows($('active-request'), request.includes(' · ') ? ['Ticker', 'Requested', 'Frequency', 'Price basis'] : ['Request'], request);
    detailRows($('download-status'), /^\d+ pages? received/.test(message) ? ['Pages', 'Rows', 'Status'] : ['Status'], message);
    $('activity-details').hidden = !request && !message;
    $('download-coverage').hidden = true;
    $('download-summary').hidden = true;
    $('download-result').hidden = true;
    $('download-lineage-box').hidden = true;
    $('download-lineage-box').open = false;
    if (title !== previousTitle || (title === 'Downloading' && message !== previousMessage)) {
      announce(title + (spokenMessage ? '. ' + spokenMessage : '.'));
    }
  }

  function recover(error) {
    clearTimeout(pollTimer);
    busy(true);
    const delay = retryDelays[failures++];
    const transient = !error?.status || error.status >= 500 || [408, 429].includes(error.status);
    const title = cancelUnconfirmed ? 'Cancellation unconfirmed' : 'Reconnecting to download';
    const request = activityRequest;
    if (delay && transient) {
      activity(title, 'Checking again in ' + delay / 1000 + (delay === 1000 ? ' second.' : ' seconds.'), request);
      pollTimer = setTimeout(jobId ? pollJob : discover, delay);
    } else {
      activity(cancelUnconfirmed ? title : 'Status unavailable',
        error?.code === 'ARTIFACT_UNAVAILABLE' ? error.message :
          'Check the local service, then check status to continue tracking this download.', request);
      checkStatus.hidden = false;
    }
  }

  checkStatus.onclick = () => {
    failures = 0;
    activity('Checking download status', '', activityRequest);
    $('activity-title').focus();
    discover(true);
  };

  async function discover(manual = false) {
    const current = ++generation;
    clearTimeout(pollTimer);
    busy(true);
    try {
      const headers = pendingKey ? {'X-Submission-Key': pendingKey} : {};
      const {items, submitted_job} = await api('jobs', undefined, headers);
      if (current !== generation) return;
      interrupted = items.filter(item => item.state === 'interrupted');
      const unmatched = pendingKey && !submitted_job;
      if (unmatched) {
        if (failures < retryDelays.length) return recover();
        track();
        activity('Download not found', 'No matching job was found. Review the request before trying again.');
      }
      const active = items.find(item => item.state !== 'interrupted');
      track(submitted_job || jobId || active?.job_id);
      if (interrupted.some(item => item.job_id === jobId)) {
        track(active?.job_id);
        $('activity').hidden = true;
      }
      if (jobId) return pollJob();
      if ((manual || failures) && !unmatched && !$('activity').hidden) {
        activity('Status restored', 'No active downloads.');
      }
      failures = 0;
      cancelUnconfirmed = false;
      busy(false);
    } catch (error) {
      if (current !== generation) return;
      if (error?.code === 'INVALID_SESSION') return bootstrap(true);
      recover(error);
    }
  }

  function renderBatch(items) {
    const active = items.filter(item => ['queued', 'running', 'waiting_for_rate_limit', 'cancel_requested'].includes(item.state));
    const saved = items.filter(item => item.state === 'completed').length;
    const first = items[0].request;
    const summary = saved + ' of ' + items.length + ' saved';
    activity(active.length ? 'Downloading tickers' : 'Batch finished', summary,
      first ? describe({request:{...first, ticker:items.length + ' tickers'}}) : '',
      active.some(item => !item.publishing && item.state !== 'cancel_requested'));
    $('cancel').disabled = false;
    $('cancel').textContent = 'Cancel remaining downloads';
    $('batch-panel').hidden = false;
    const rows = $('batch-rows');
    rows.replaceChildren();
    for (const item of items) {
      const row = rows.insertRow();
      const name = item.request?.ticker || 'Unknown';
      row.insertCell().textContent = name;
      row.insertCell().textContent = item.state === 'waiting_for_rate_limit' ?
        'Retry in ' + item.retry_after_seconds + ' s' : item.state.replaceAll('_', ' ');
      row.insertCell().textContent = item.completed_pages;
      row.insertCell().textContent = item.observed_rows;
      const result = row.insertCell();
      if (item.dataset_id) {
        const link = document.createElement('a');
        link.href = '#saved/' + item.dataset_id;
        link.textContent = 'Open ' + name;
        result.append(link);
      } else if (item.error) result.textContent = errors[item.error] || 'Download failed.';
    }
    if (active.length) {
      pollTimer = setTimeout(pollJob, 1000);
    } else {
      track();
      submissionKey = crypto.randomUUID();
      busy(false);
      window.dispatchEvent(new Event('drift-dataset-saved'));
      if (items.some(item => item.state === 'interrupted')) discover();
    }
  }

  async function pollJob() {
    const current = ++generation;
    clearTimeout(pollTimer);
    try {
      const status = await api('jobs/' + jobId);
      if (current !== generation) return;
      failures = 0;
      if (status.batch) {
        cancelUnconfirmed = false;
        return renderBatch(status.batch);
      }
      if (cancelUnconfirmed && ['queued', 'running', 'waiting_for_rate_limit'].includes(status.state) && !status.publishing) {
        activity('Download still active', 'Cancellation was not confirmed. You can try cancelling again.', describe(status), true);
        $('cancel').disabled = false;
        pollTimer = setTimeout(pollJob, 1000);
        return;
      }
      cancelUnconfirmed = false;
      if (status.state === 'completed' && status.removed) {
        activity('Removed from Saved data', 'Local download files were retained.');
      } else if (status.state === 'completed') {
        const result = status.result, coverage = status.coverage;
        activity('Download saved', '', '', false,
          result.ticker + ' · ' + result.row_count + (result.row_count === 1 ? ' saved row.' : ' saved rows.'));
        $('download-ticker').textContent = result.ticker;
        $('result-basis').textContent = priceBasisLabel(result.adjusted);
        renderDateRange($('download-requested'), result.start, result.end);
        renderDateRange($('download-observed'), result.observed_start, result.observed_end);
        $('download-rows').textContent = result.row_count.toLocaleString();
        $('download-summary').hidden = false;
        renderCoverage($('download-coverage'), result, coverage, status.coverage_runs);
        $('download-coverage').hidden = false;
        $('open-result').href = '#saved/' + status.dataset_id;
        $('export-result').href = '/api/v1/datasets/' + status.dataset_id + '/parquet';
        $('result-csv').href = '/api/v1/datasets/' + status.dataset_id + '/csv';
        $('download-result').hidden = false;
        renderLineage($('download-lineage'), {
          pages: result.page_fingerprints.length, path: result.location,
          id: status.dataset_id, checksum: result.parquet_hash,
        });
        $('download-lineage-box').hidden = false;
        window.dispatchEvent(new Event('drift-dataset-saved'));
      } else if (status.state === 'cancelled' || status.state === 'failed') {
        activity(status.error === 'no_new_bars' ? 'No new bars' : status.state === 'cancelled' ? 'Download cancelled' : 'Download failed',
          progress(status) + '. ' + (status.state === 'cancelled' ? 'No dataset was published.' :
            errors[status.error] || 'Review a new request and try again.'), describe(status));
      } else if (status.state === 'interrupted') {
        track();
        $('activity').hidden = true;
        return discover();
      } else {
        const pending = status.state === 'cancel_requested';
        const waiting = status.state === 'waiting_for_rate_limit';
        const title = pending ? 'Cancellation pending' : status.publishing ? 'Saving dataset' :
          waiting ? 'Waiting for the provider' : 'Downloading';
        const note = pending ? ' · Stopping when the in-flight request finishes.' :
          waiting ? ' · Retry in ' + status.retry_after_seconds + ' seconds' : '';
        activity(title, progress(status) + note, describe(status), !pending && !status.publishing);
        $('cancel').disabled = false;
        pollTimer = setTimeout(pollJob, 1000);
        return;
      }
      track();
      submissionKey = crypto.randomUUID();
      busy(false);
    } catch (error) {
      if (current !== generation) return;
      if (error?.code === 'INVALID_SESSION') return bootstrap(true);
      if (error?.code === 'JOB_NOT_FOUND') {
        track();
        activity('Download not found', 'Check Saved data and confirm the workspace.');
        return discover();
      }
      recover(error);
    }
  }

  $('cancel').onclick = async () => {
    const current = ++generation;
    clearTimeout(pollTimer);
    $('activity-title').focus();
    $('cancel').disabled = true;
    cancelUnconfirmed = true;
    try {
      await api('jobs/' + jobId + '/cancel', {});
    } catch (error) {
      if (current !== generation) return;
      if (error?.code === 'INVALID_SESSION') return bootstrap(true);
      // Read back the job state even if the cancellation response was lost.
    }
    if (current === generation) pollJob();
  };

  async function startJob(item) {
    if ($('download').disabled || (!item && !previewId)) return;
    const current = ++generation;
    busy(true);
    failures = 0;
    track(item?.job_id, item ? undefined : submissionKey);
    activity(item ? 'Verifying saved pages' : 'Starting download', '', item ? describe(item) : '');
    $('activity-title').focus();
    try {
      const result = item ? await api('jobs/' + item.job_id + '/resume', {}) :
        await api('jobs', {preview_id: previewId, idempotency_key: submissionKey});
      if (current !== generation) return;
      track(result.job_id);
      interrupted = interrupted.filter(job => job.job_id !== jobId);
      renderRecovery();
      pollJob();
    } catch (error) {
      if (current !== generation) return;
      if (!error?.status || error.status >= 500) return recover(error);
      track();
      if (item && error?.code === 'CHECKPOINT_INVALID') item.invalid = true;
      busy(false);
      if (['INVALID_SESSION', 'CREDENTIAL_REQUIRED'].includes(error?.code)) {
        $('activity').hidden = true;
        return bootstrap(true);
      }
      activity('Could not start download', error?.code ? error.message : 'Reload to check the download.');
      if (['INVALID_JOB_STATE', 'JOB_BUSY'].includes(error?.code)) discover();
    }
  }
  $('download').onclick = () => startJob();
  $('resolve').onclick = () => lookup(false);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && !$('builder').hidden) checkSession();
  });
  $('lookup').onsubmit = event => {
    event.preventDefault();
    lookup(true);
  };
  bootstrap();
})();
