from __future__ import annotations

import time
import tracemalloc
from dataclasses import dataclass
from typing import Mapping

from converters import CurrencyConverter, ExchangeRateApiProvider


class _FakeResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Mapping[str, float]]:
        rates = {f"C{i}": float(i + 1) for i in range(300)}
        rates.update({"RUB": 81.01, "EUR": 0.864, "GBP": 0.748, "CNY": 6.91})
        return {"rates": rates}


@dataclass
class _Counter:
    api_calls: int = 0
    rate_maps_created: int = 0


class _NoCacheProvider(ExchangeRateApiProvider):
    def __init__(self, counter: _Counter) -> None:
        super().__init__(cache_ttl_seconds=0.0)
        self._counter = counter

    def get_rates(self, base_currency: str) -> Mapping[str, float]:
        response = self._session.get(self.api_url_template.format(base=base_currency.upper()), timeout=self.timeout_seconds)
        response.raise_for_status()
        payload = response.json()["rates"]
        self._counter.rate_maps_created += 1
        return {str(k).upper(): float(v) for k, v in payload.items()}


class _OptimizedProvider(ExchangeRateApiProvider):
    def __init__(self, counter: _Counter) -> None:
        super().__init__(cache_ttl_seconds=60.0)
        self._counter = counter

    def get_rates(self, base_currency: str) -> Mapping[str, float]:
        before = self._counter.api_calls
        rates = super().get_rates(base_currency)
        if self._counter.api_calls > before:
            self._counter.rate_maps_created += 1
        return rates


def _attach_fake_transport(provider: ExchangeRateApiProvider, counter: _Counter, delay_seconds: float = 0.003) -> None:
    def fake_get(url: str, timeout: float) -> _FakeResponse:
        counter.api_calls += 1
        time.sleep(delay_seconds)
        return _FakeResponse()

    provider._session.get = fake_get 


def _run_baseline(iterations: int) -> tuple[float, int, int, int]:
    counter = _Counter()
    provider = _NoCacheProvider(counter)
    _attach_fake_transport(provider, counter)
    converter = CurrencyConverter(provider=provider, base_currency="USD")
    targets = ["RUB", "EUR", "GBP", "CNY"]

    tracemalloc.start()
    start = time.perf_counter()
    for _ in range(iterations):
        for target in targets:
            converter.convert(100.0, target)
    elapsed = time.perf_counter() - start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return elapsed, counter.api_calls, counter.rate_maps_created, peak


def _run_optimized(iterations: int) -> tuple[float, int, int, int]:
    counter = _Counter()
    provider = _OptimizedProvider(counter)
    _attach_fake_transport(provider, counter)
    converter = CurrencyConverter(provider=provider, base_currency="USD")
    targets = ["RUB", "EUR", "GBP", "CNY"]

    tracemalloc.start()
    start = time.perf_counter()
    for _ in range(iterations):
        converter.convert_many(100.0, targets)
    elapsed = time.perf_counter() - start
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return elapsed, counter.api_calls, counter.rate_maps_created, peak


def main() -> None:
    iterations = 200
    base_time, base_calls, base_maps, base_peak = _run_baseline(iterations)
    opt_time, opt_calls, opt_maps, opt_peak = _run_optimized(iterations)

    print("=== Synthetic profiling ===")
    print(f"iterations: {iterations}")
    print(f"baseline:  time={base_time:.4f}s, api_calls={base_calls}, rate_maps={base_maps}, peak_mem={base_peak} bytes")
    print(f"optimized: time={opt_time:.4f}s, api_calls={opt_calls}, rate_maps={opt_maps}, peak_mem={opt_peak} bytes")
    print(f"speedup: {base_time / opt_time:.2f}x")
    print(f"request reduction: {base_calls / max(opt_calls, 1):.2f}x")
    print(f"map allocation reduction: {base_maps / max(opt_maps, 1):.2f}x")


if __name__ == "__main__":
    main()
