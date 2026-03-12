import sys
import time
from contextlib import contextmanager
from log.simple_logger import log_perf

class Timers:

    def __init__(self, enabled: bool = False):
        self.enabled = enabled
        self.acc = {}     #nombre y tiempo acumulado (seg)
        self.count = {}   #nombre y conteo de llamadas

    @contextmanager
    def timeit(self, name: str):
        if not self.enabled:
            yield
            return
        t0 = time.perf_counter()
        try:
            yield
        finally:
            dt = time.perf_counter() - t0
            self.acc[name] = self.acc.get(name, 0.0) + dt
            self.count[name] = self.count.get(name, 0) + 1

    def report(self, file=None, header="[timers]", cfg=None):
        if not self.enabled:
            return
        # Verificar DEBUG_TIMERS si cfg está disponible
        if cfg is not None:
            if not getattr(cfg, 'DEBUG_TIMERS', False):
                # Si DEBUG_TIMERS está desactivado, no mostrar nada
                return
            # Usar log_test que respeta DEBUG_TEST, pero ya verificamos DEBUG_TIMERS arriba
            log_perf(f"{header} totals (seconds):", cfg)
            for k in sorted(self.acc):
                avg = self.acc[k] / max(self.count.get(k, 1), 1)
                log_perf(f"  - {k:12s} total={self.acc[k]:9.4f}  calls={self.count[k]:5d}  avg={avg:8.5f}", cfg)
        else:
            # Fallback para compatibilidad cuando no hay cfg
            out = file or sys.stderr
            print(f"{header} totals (seconds):", file=out)
            for k in sorted(self.acc):
                avg = self.acc[k] / max(self.count.get(k, 1), 1)
                print(f"  - {k:12s} total={self.acc[k]:9.4f}  calls={self.count[k]:5d}  avg={avg:8.5f}", file=out)