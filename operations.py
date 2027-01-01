"""Process-local counters without user data, paths, or dynamic labels."""
from collections import Counter
from threading import Lock
from time import perf_counter

from fastapi.responses import PlainTextResponse


def instrument(app):
    lock = Lock()
    counts = Counter()
    seconds = 0.0

    @app.middleware("http")
    async def observe(request, call_next):
        nonlocal seconds
        if request.url.path in ("/healthz", "/metrics"):
            return await call_next(request)
        start = perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            with lock:
                counts[status // 100] += 1
                seconds += perf_counter() - start

    @app.get("/healthz", include_in_schema=False)
    def health():
        return {"status": "ok"}

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        with lock:
            lines = ["# TYPE http_requests_total counter"]
            for code in range(1, 6):
                lines.append(f'http_requests_total{{status="{code}xx"}} {counts[code]}')
            lines.extend(["# TYPE http_response_header_seconds_total counter",
                          f"http_response_header_seconds_total {seconds:.6f}"])
        return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
