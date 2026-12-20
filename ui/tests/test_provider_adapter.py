"""Offline tests for the bounded U04 provider adapter."""
from datetime import date, datetime, timezone
from pathlib import Path
import importlib.util
import json
import sys
import unittest

from drift_data.provider.auth import Credential
from drift_data.provider.errors import FailureCode, ProviderError
from drift_data.provider.http import Response
from drift_data.provider.transport import Policy, Transport

spec = importlib.util.spec_from_file_location('u04_provider_adapter', Path(__file__).resolve().parents[1] / 'provider_adapter.py')
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

SECRET = 'synthetic-secret-key'
HOST = 'https://api.massive.com'


def response(value=None, status=200, headers=None):
    return Response(status, headers or {}, json.dumps(value if value is not None else {}).encode())


def reference(ticker='AAPL', **changes):
    value = {'ticker': ticker, 'name': 'Example', 'primary_exchange': 'XNYS', 'active': True,
             'market': 'stocks', 'locale': 'us', 'currency_name': 'usd', 'type': 'CS'}
    value.update(changes)
    return response({'status': 'OK', 'results': value})


def aggregates(ticker='AAPL', next_url=None, **changes):
    payload = {'status': 'OK', 'ticker': ticker, 'adjusted': False,
               'results': [{'o': 10.1, 'h': 11, 'l': 10, 'c': 10.5, 'v': 100, 't': 1735837200000}]}
    if next_url:
        payload['next_url'] = next_url
    payload.update(changes)
    return response(payload)


class FakeAdapter:
    def __init__(self, events):
        self.events = list(events)
        self.urls = []

    def send(self, url, headers, **kwargs):
        self.urls.append(url)
        event = self.events.pop(0)
        if isinstance(event, Exception):
            raise event
        return event


class ProviderTests(unittest.TestCase):
    def client(self, events, **limits):
        adapter = FakeAdapter(events)
        clock = [0.0]
        def sleep(seconds):
            clock[0] += seconds
        adapter.clock = clock
        client = module.DailyProvider(Credential(SECRET), online=True, adapter=adapter,
            policy=Policy(allowed_hosts=('api.massive.com',), **limits),
            clock=lambda: clock[0], sleep=sleep, wall_clock=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc), jitter=lambda: 0)
        return client, adapter

    def request(self, ticker='AAPL'):
        return module.DailyRequest(ticker, date(2025, 1, 2), date(2025, 1, 3))

    def test_adjusted_pagination_and_response_basis(self):
        with self.assertRaises(module.AdapterError):
            module.DailyRequest('AAPL', date(2025, 1, 2), date(2025, 1, 3), 'false')
        request = module.DailyRequest('AAPL', date(2025, 1, 2), date(2025, 1, 3), True)
        cursor = HOST + '/v2/aggs/ticker/AAPL/range/1/day/2025-01-02/2025-01-03?cursor=next'
        first = aggregates(adjusted=True, next_url=cursor)
        second = aggregates(adjusted=True)
        client, adapter = self.client([reference(), first, second])
        result = client.fetch(request)
        self.assertEqual(len(result.pages.pages), 2)
        self.assertTrue(all('adjusted=true' in url for url in adapter.urls[1:]))
        client, adapter = self.client([second])
        resumed = client.fetch(request, instrument=result.instrument, resume_pages=result.pages.pages[:1])
        self.assertIn('adjusted=true', adapter.urls[0])
        self.assertEqual(len(resumed.pages.pages), 2)
        for invalid, code in [
            (aggregates(), FailureCode.RESPONSE),
            (aggregates(adjusted=True, next_url=cursor + '&adjusted=false'), FailureCode.URL),
        ]:
            client, _ = self.client([reference(), invalid])
            with self.assertRaises(ProviderError) as caught:
                client.fetch(request)
            self.assertEqual(caught.exception.code, code)

    def test_normalized_and_punctuated_tickers_and_page_callback(self):
        for ticker in ('AAPL', 'XOM', 'BRK.B', 'BRK-B'):
            with self.subTest(ticker=ticker):
                client, adapter = self.client([reference(ticker), aggregates(ticker)])
                pages = []
                result = client.fetch(self.request('  '+ticker.lower()+' '), on_page=pages.append)
                self.assertEqual(result.instrument.ticker, ticker)
                self.assertEqual(result.pages.row_count, 1)
                self.assertEqual(len(pages), 1)
                self.assertIn('/ticker/'+ticker+'/range/1/day/2025-01-02/2025-01-03', adapter.urls[1])
                self.assertIn('adjusted=false', adapter.urls[1])
                self.assertNotIn(SECRET, repr(pages))

    def test_invalid_inputs_and_unknown_unsupported(self):
        for symbol in ('../AAPL', 'X:AAPL', '', 'a/b', 'AAPL?x=1'):
            with self.subTest(symbol=symbol), self.assertRaises(module.AdapterError):
                self.request(symbol)
        with self.assertRaises(module.AdapterError):
            module.DailyRequest('XOM', date(2025, 1, 3), date(2025, 1, 2))
        with self.assertRaises(module.AdapterError):
            module.DailyRequest('XOM', date(2020, 1, 1), date(2026, 1, 2))
        for event, code in [(response(status=404), module.AdapterCode.TICKER_NOT_FOUND),
                            (reference(type='CRYPTO'), module.AdapterCode.UNSUPPORTED_INSTRUMENT),
                            (reference(currency_name='eur'), module.AdapterCode.UNSUPPORTED_INSTRUMENT)]:
            client, _ = self.client([event])
            with self.assertRaises(module.AdapterError) as caught:
                client.resolve('AAPL')
            self.assertEqual(caught.exception.code, code)

    def test_complete_pages_and_raw_evidence_callback(self):
        path = '/v2/aggs/ticker/AAPL/range/1/day/2025-01-02/2025-01-03'
        client, adapter = self.client([reference(), aggregates(next_url=HOST + path + '?cursor=next'), aggregates()])
        captured = []
        result = client.fetch(self.request(), on_page=captured.append)
        self.assertTrue(result.pages.complete)
        self.assertEqual(result.pages.row_count, 2)
        self.assertEqual([page.page_index for page in captured], [1, 2])
        self.assertEqual(captured[0].next_page_fingerprint, captured[1].request_fingerprint)
        self.assertNotIn(SECRET.encode(), captured[0].sanitized_body)
        self.assertIn('cursor=next', adapter.urls[-1])

    def test_wrong_symbol_and_malformed_bars(self):
        for event in (aggregates('MSFT'), aggregates(results=[{'t': 123}])):
            client, _ = self.client([reference(), event])
            with self.assertRaises((ProviderError, module.AdapterError)):
                client.fetch(self.request())
        client, _ = self.client([reference('MSFT')])
        with self.assertRaises(module.AdapterError) as caught:
            client.resolve('AAPL')
        self.assertEqual(caught.exception.code, module.AdapterCode.SYMBOL_MISMATCH)

    def test_pagination_cycle_and_cross_host(self):
        path = '/v2/aggs/ticker/AAPL/range/1/day/2025-01-02/2025-01-03'
        for next_url, expected in ((HOST+path+'?cursor=x', FailureCode.CYCLE),
                                   ('https://evil.example'+path+'?cursor=x', FailureCode.URL)):
            events = [reference(), aggregates(next_url=next_url)]
            if expected == FailureCode.CYCLE:
                events.append(aggregates(next_url=next_url))
            client, _ = self.client(events)
            with self.assertRaises(ProviderError) as caught:
                client.fetch(self.request())
            self.assertEqual(caught.exception.code, expected)

    def test_http_errors_and_retry_budget(self):
        for status, expected in ((401, FailureCode.AUTH), (403, FailureCode.ACCESS), (429, FailureCode.RETRIES), (503, FailureCode.RETRIES)):
            client, adapter = self.client([response(status=status)]*2, max_attempts=2)
            with self.assertRaises(ProviderError) as caught:
                client.resolve('AAPL')
            self.assertEqual(caught.exception.code, expected)
            self.assertNotIn(SECRET, str(caught.exception))
        client, adapter = self.client([TimeoutError(SECRET)]*2, max_attempts=2)
        with self.assertRaises(ProviderError) as caught:
            client.resolve('AAPL')
        self.assertEqual(caught.exception.code, FailureCode.RETRIES)

    def test_empty_result_and_unsafe_pagination_parameters(self):
        client, _ = self.client([reference(), response({'status': 'OK', 'ticker': 'AAPL', 'adjusted': False, 'resultsCount': 0})])
        self.assertTrue(client.fetch(self.request()).pages.empty)
        path = '/v2/aggs/ticker/AAPL/range/1/day/2025-01-02/2025-01-03'
        for query in ('sort=desc&cursor=x', 'ticker=MSFT&cursor=x', 'adjusted=true&cursor=x', 'cursor='):
            client, adapter = self.client([reference(), aggregates(next_url=HOST + path + '?' + query)])
            with self.subTest(query=query), self.assertRaises(ProviderError) as caught:
                client.fetch(self.request())
            self.assertEqual(caught.exception.code, FailureCode.URL)
            self.assertEqual(len(adapter.urls), 2)

    def test_explicit_retry_after_is_honored(self):
        client, adapter = self.client([response(status=429, headers={'Retry-After': '30'}), reference()])
        self.assertEqual(client.resolve('AAPL').ticker, 'AAPL')
        self.assertEqual(len(adapter.urls), 2)
        self.assertGreaterEqual(adapter.clock[0], 30)

    def test_legacy_policy_remains_restricted(self):
        transport = Transport(Credential(SECRET), online=True, adapter=FakeAdapter([]))
        with self.assertRaises(ProviderError) as caught:
            transport.fetch('https://api.polygon.io/v3/reference/tickers/AAPL')
        self.assertEqual(caught.exception.code, FailureCode.URL)


if __name__ == '__main__':
    unittest.main()
