(() => {
  const key = $('key');
  const ticker = $('symbol-input');
  let session, revision = 0, expiry, previewExpiry, previewId;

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
