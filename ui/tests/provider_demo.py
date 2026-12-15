"""Show ticker validation with synthetic provider responses and no network."""
from test_provider_adapter import ProviderTests, reference


def main():
    fixtures = ProviderTests()
    for ticker in ('AAPL', 'BRK.B'):
        client, _ = fixtures.client([reference(ticker)])
        instrument = client.resolve(ticker)
        print(f'{instrument.ticker}: {instrument.instrument_type}, {instrument.currency}, {instrument.exchange} (synthetic)')
    client, _ = fixtures.client([])
    try:
        client.resolve('INVALID/TICKER')
    except ValueError as error:
        print(f'Invalid ticker: {error} (synthetic)')


if __name__ == '__main__':
    main()
