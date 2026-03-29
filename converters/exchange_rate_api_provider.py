from __future__ import annotations

from dataclasses import dataclass, field
from time import monotonic
from typing import Mapping
from types import MappingProxyType

import requests

from .currency_converter import ExchangeRatesError, ExchangeRatesProvider


@dataclass(slots=True)
class ExchangeRateApiProvider(ExchangeRatesProvider):
    api_url_template: str = "https://api.exchangerate-api.com/v4/latest/{base}"
    timeout_seconds: float = 10.0
    cache_ttl_seconds: float = 300.0
    _session: requests.Session = field(init=False, repr=False)
    _rates_cache: dict[str, tuple[float, Mapping[str, float]]] = field(init=False, repr=False, default_factory=dict)

    def __post_init__(self) -> None:
        self._session = requests.Session()

    def get_rates(self, base_currency: str) -> Mapping[str, float]:
        base = base_currency.upper()
        now = monotonic()
        cached = self._rates_cache.get(base)
        if cached is not None:
            cached_at, cached_rates = cached
            if now - cached_at <= self.cache_ttl_seconds:
                return cached_rates

        url = self.api_url_template.format(base=base)

        try:
            response = self._session.get(url, timeout=self.timeout_seconds)
            response.raise_for_status()
            data = response.json()
            rates = data["rates"]
        except (requests.RequestException, ValueError, KeyError) as e:
            raise ExchangeRatesError(f"Failed to fetch exchange rates for {base}") from e

        if not isinstance(rates, dict) or not rates:
            raise ExchangeRatesError(f"Invalid rates payload for {base}")

        frozen_rates = MappingProxyType({str(k).upper(): float(v) for k, v in rates.items()})
        self._rates_cache[base] = (now, frozen_rates)
        return frozen_rates

