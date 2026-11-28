from types import SimpleNamespace

from buzz_brain import resources


def test_linux_resource_sample_reports_system_baseline_peak_and_cpu(monkeypatch):
    monkeypatch.setattr(resources, "sys", SimpleNamespace(platform="linux"))
    sample_count = 0

    def memory():
        nonlocal sample_count
        sample_count += 1
        return 8192, 4096 if sample_count == 1 else 2048

    counters = iter(((100, 20), (200, 45)))
    monkeypatch.setattr(resources, "_memory", memory)
    monkeypatch.setattr(resources, "_cpu", lambda: next(counters))
    with resources.ResourceSample(enabled=True) as sample:
        pass
    assert sample.metrics == {
        "host_ram_baseline_bytes": 4096,
        "host_ram_peak_bytes": 6144,
        "host_cpu_percent": 75.0,
    }
    assert not sample.thread.is_alive()


def test_no_resource_sample_for_a_remote_service(monkeypatch):
    monkeypatch.setattr(resources, "sys", SimpleNamespace(platform="linux"))
    with resources.ResourceSample(enabled=False) as sample:
        pass
    assert sample.metrics == {} and sample.thread is None
