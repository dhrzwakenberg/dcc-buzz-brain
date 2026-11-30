"""Optional whole-host measurements for a local Linux Ollama benchmark."""

import os
from pathlib import Path
import platform
import sys
from threading import Event, Thread


def _memory():
    values = {}
    with Path("/proc/meminfo").open() as stream:
        for line in stream:
            name, value = line.split(":", 1)
            if name in ("MemTotal", "MemAvailable"):
                values[name] = int(value.split()[0]) * 1024
            if len(values) == 2:
                break
    return values["MemTotal"], values["MemAvailable"]


def _cpu():
    with Path("/proc/stat").open() as stream:
        fields = [int(item) for item in stream.readline().split()[1:9]]
    # Guest time already contributes to user time. I/O wait is counted as idle.
    return sum(fields), fields[3] + fields[4]


def host_info():
    cpu = platform.processor()
    ram = None
    if sys.platform.startswith("linux"):
        try:
            ram, _ = _memory()
            with Path("/proc/cpuinfo").open() as stream:
                for line in stream:
                    if line.startswith("model name"):
                        cpu = line.split(":", 1)[1].strip()
                        break
        except (OSError, ValueError, KeyError, IndexError):
            pass
    return {"os": platform.platform(), "cpu": cpu or platform.machine(),
            "logical_cpus": os.cpu_count(), "ram_bytes": ram}


class ResourceSample:
    def __init__(self, enabled):
        self.enabled = enabled and sys.platform.startswith("linux")
        self.metrics = {}

    def __enter__(self):
        self.stop = Event()
        self.thread = None
        if self.enabled:
            try:
                total, available = _memory()
                self.first_cpu = _cpu()
                self.baseline = self.peak = total - available
            except (OSError, ValueError, KeyError, IndexError):
                return self
            self.thread = Thread(target=self._poll, daemon=True)
            self.thread.start()
        return self

    def _sample_memory(self):
        try:
            total, available = _memory()
            self.peak = max(self.peak, total - available)
        except (OSError, ValueError, KeyError):
            pass

    def _poll(self):
        while not self.stop.wait(0.25):
            self._sample_memory()

    def __exit__(self, *_):
        if self.thread is None:
            return
        self.stop.set()
        self.thread.join()
        self._sample_memory()
        self.metrics.update({"host_ram_baseline_bytes": self.baseline, "host_ram_peak_bytes": self.peak})
        try:
            total, idle = _cpu()
            elapsed = total - self.first_cpu[0]
            if elapsed > 0:
                busy = elapsed - (idle - self.first_cpu[1])
                self.metrics["host_cpu_percent"] = round(100 * max(0, min(elapsed, busy)) / elapsed, 1)
        except (OSError, ValueError, IndexError):
            pass
