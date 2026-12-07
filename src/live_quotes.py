"""Coordinate production-capable adapters without depending on carrier schemas."""

from src.carrier_adapter import QuoteResponse


def collect_quotes(providers, request):
    results = {}
    for name, provider in providers.items():
        try:
            results[name] = provider.quotes(request)
        except (OSError, ValueError):
            results[name] = QuoteResponse(unavailable_reason="This carrier could not return a usable response.")
    return results
