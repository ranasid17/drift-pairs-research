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
  }

  function mask(visible) {
    key.type = visible ? 'text' : 'password';
    $('reveal').textContent = visible ? 'Hide' : 'Show';
    $('reveal').setAttribute('aria-label', $('reveal').textContent + ' API key');
  }

  function present(online) {
    key.value = '';
    mask(false);
    $('builder').hidden = !online;
    $('auth').hidden = online;
    $('disconnect').hidden = !online;
    $('state').classList.toggle('online', online);
    $('state').textContent = online ? 'Connected' : 'Disconnected';
    $('notice').textContent = online
      ? 'Reference access verified. Historical coverage depends on your plan. Disconnect to clear the session key.'
      : session.fixture ? 'Use demo-connect to try a successful connection.'
      : 'Drift keeps your key in server memory until disconnect, 30 minutes of inactivity or shutdown. Connect checks the AAPL reference record.';
    clearReview();
  }

  function problem(id, message) {
    $(id).textContent = message;
    $(id).focus();
  }

  async function api(path, data) {
    const response = await fetch('/api/v1/' + path, data === undefined ? {} : {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token},
      body: JSON.stringify(data)
    });
    const result = await response.json();
    if (!response.ok) throw result.error;
    return result;
  }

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
    try {
      const info = await api('session/bootstrap');
      if (current !== revision) return;
      session = info;
      $('fixture').hidden = !info.fixture;
      $('key-label').textContent = info.fixture ? 'Demo key' : 'Massive API key';
      $('from').value ||= info.dates.start;
      $('to').value ||= info.dates.end;
      $('submit-key').disabled = false;
      $('auth-error').textContent = expired && !info.connected ? 'Session expired. Connect again to continue.' : '';
      present(info.connected);
      if (info.connected) armExpiry();
      jobId = sessionStorage.getItem('drift-active-job');
      if (jobId) pollJob();
    } catch {
      $('state').textContent = 'Unavailable';
      problem('auth-error', 'Session unavailable. Check for another active browser session and reload.');
    }
  }

  $('reveal').onclick = () => mask(key.type === 'password');
  $('auth').onsubmit = async event => {
    event.preventDefault();
    if ($('submit-key').disabled) return;
    const current = ++revision;
    $('auth-error').textContent = '';
    $('state').textContent = 'Connecting…';
    $('submit-key').disabled = true;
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
      ticker.focus();
    } catch (error) {
      if (current !== revision) return;
      if (error?.code === 'INVALID_SESSION') return bootstrap(true);
      present(false);
      problem('auth-error', error?.code ? error.message : 'Connection failed. Check the service and retry.');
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
      key.focus();
    } catch (error) {
      if (error?.code === 'INVALID_SESSION') return bootstrap(true);
      problem('auth-error', 'Disconnect could not be confirmed. Retry or stop the local service.');
    } finally {
      $('disconnect').disabled = false;
    }
  };

  $('lookup').oninput = () => {
    ++revision;
    clearReview();
  };

  async function lookup(preview) {
    const current = ++revision;
    clearReview();
    const data = {ticker: ticker.value};
    if (preview) Object.assign(data, {start: $('from').value, end: $('to').value});
    $('resolve').disabled = $('preview').disabled = true;
    $('instrument').textContent = 'Checking request…';
    armExpiry();
    try {
      const result = await api(preview ? 'downloads/preview' : 'instruments/resolve', data);
      if (current !== revision) return;
      ticker.value = result.ticker;
      $('instrument').textContent = [result.ticker, result.name, result.type, result.exchange, result.currency].join(' · ');
      if (preview) {
        previewId = result.preview_id;
        submissionKey = crypto.randomUUID();
        $('period').textContent = result.ticker + ' · ' + result.start + ' through ' + result.end;
        $('destination').textContent = 'Destination · ' + result.destination;
        $('review').hidden = false;
        $('review').focus();
        previewExpiry = setTimeout(clearReview, result.expires_in * 1000);
      }
    } catch (error) {
      if (current !== revision) return;
      clearReview();
      if (['INVALID_SESSION', 'CREDENTIAL_REQUIRED', 'CREDENTIAL_REJECTED'].includes(error?.code)) return bootstrap(true);
      problem('request-error', error?.code ? error.message : 'Request failed. Check the service and retry.');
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
    publication_failed: 'The data could not be saved. Check workspace permissions.'
  };
  async function pollJob() {
    if (!jobId) return;
    try {
      const status = await api('jobs/' + jobId);
      const progress = status.completed_pages + ' pages received · ' + status.observed_rows + ' rows';
      if (status.state === 'completed') {
        const result = status.result, coverage = status.coverage;
        const missing = coverage.missing_sessions.length ? coverage.missing_sessions.join(', ') : 'None';
        $('download-status').textContent =
          'Saved ' + result.ticker + '. Requested ' + result.start + ' through ' + result.end +
          '. Observed ' + (result.observed_start || 'no rows') + (result.observed_end ? ' through ' + result.observed_end : '') +
          '. ' + result.row_count + ' rows across ' + result.page_fingerprints.length + ' pages. Coverage: ' +
          coverage.outcome + '. Missing sessions: ' + missing + '. Parquet: ' + result.location;
        $('download').disabled = false;
        window.dispatchEvent(new Event('drift-dataset-saved'));
        jobId = null;
        sessionStorage.removeItem('drift-active-job');
        submissionKey = crypto.randomUUID();
      } else if (['failed', 'cancelled', 'interrupted'].includes(status.state)) {
        $('download-status').textContent = errors[status.error] ||
          'Download ' + status.state + '. Review the request and try again.';
        $('download').disabled = false;
        jobId = null;
        sessionStorage.removeItem('drift-active-job');
        submissionKey = crypto.randomUUID();
      } else {
        $('download-status').textContent = status.state === 'waiting_for_rate_limit'
          ? 'Waiting for the provider · retry in ' + status.retry_after_seconds + ' seconds · ' + progress
          : 'Downloading · ' + progress;
        pollTimer = setTimeout(pollJob, 1000);
      }
    } catch (error) {
      $('download-status').textContent = error?.message || 'Could not check download status. Reload and try again.';
      $('download').disabled = false;
    }
  }
  $('download').onclick = async () => {
    if (!previewId || $('download').disabled) return;
    $('download').disabled = true;
    $('download-status').textContent = 'Starting download…';
    try {
      const result = await api('jobs', {preview_id: previewId, idempotency_key: submissionKey});
      jobId = result.job_id;
      sessionStorage.setItem('drift-active-job', jobId);
      await pollJob();
    } catch (error) {
      $('download-status').textContent = error?.message || 'Could not start download. Try again.';
      $('download').disabled = false;
    }
  };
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
