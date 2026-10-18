import os, time, threading
from collections import deque

_lock = threading.Lock()
_samples = deque(maxlen=5000)
_started = time.time()

def record(elapsed_ms: float):
    watts = float(os.getenv("NEURIR_CPU_WATTS", "35"))
    grid = float(os.getenv("NEURIR_GRID_GCO2_PER_KWH", "450"))
    # Approximation only: CPU power assumption multiplied by request wall time.
    wh = watts * (max(elapsed_ms, 0) / 1000) / 3600
    gco2 = wh / 1000 * grid
    with _lock:
        _samples.append({"elapsed_ms": elapsed_ms, "wh_estimate": wh, "gco2_estimate": gco2})

def snapshot():
    with _lock:
        rows = list(_samples)
    latencies = sorted(x["elapsed_ms"] for x in rows)
    def percentile(p):
        if not latencies: return 0.0
        return round(latencies[min(int((len(latencies)-1)*p), len(latencies)-1)], 2)
    return {
        "requests_recorded": len(rows),
        "uptime_seconds": round(time.time()-_started, 1),
        "latency_ms": {"p50": percentile(.50), "p95": percentile(.95), "p99": percentile(.99)},
        "estimated_wh_total": round(sum(x["wh_estimate"] for x in rows), 8),
        "estimated_gco2_total": round(sum(x["gco2_estimate"] for x in rows), 8),
        "measurement_note": "Estimate based on configured constant CPU watts and request wall time. Not hardware-metered."
    }
