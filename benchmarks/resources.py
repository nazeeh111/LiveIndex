"""Process counters and file sampling. Null means that the host exposed no counter."""

from __future__ import annotations

import ctypes
import os
import platform
import resource
import stat
import sys
import threading
import time
from pathlib import Path

import psutil

APPLE = sys.platform == "darwin"
PROCESS = psutil.Process()


def apple_counters():
    # Darwin sys/resource.h, rusage_info_v6. A 16-byte UUID precedes the uint64 fields.
    data = (ctypes.c_uint64 * 80)()
    if ctypes.CDLL(None).proc_pid_rusage(os.getpid(), 6, ctypes.byref(data)) != 0:
        return {}
    return {
        "read_bytes": data[18],
        "write_bytes": data[19],
        "logical_write": data[29],
        "instructions": data[31],
        "cycles": data[32],
        "energy_nj": data[42],
    }


def counters():
    usage = resource.getrusage(resource.RUSAGE_SELF)
    result = {
        "cpu_s": time.process_time(),
        "minor_faults": usage.ru_minflt,
        "major_faults": usage.ru_majflt,
        "voluntary_switches": usage.ru_nvcsw,
        "involuntary_switches": usage.ru_nivcsw,
    }
    if APPLE:
        result.update(apple_counters())
    elif Path("/proc/self/io").exists():
        values = {
            k: int(v)
            for k, v in (row.split(":") for row in Path("/proc/self/io").read_text().splitlines())
        }
        result.update(
            read_bytes=values["read_bytes"],
            write_bytes=values["write_bytes"],
            logical_read=values["rchar"],
            logical_write=values["wchar"],
        )
    return result


def change(before, after):
    out = {k: after[k] - v for k, v in before.items() if k in after}
    out["energy_j"] = out.pop("energy_nj", 0) / 1e9 or None
    return out


def peak_rss():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if APPLE else 1024)


def proc_kib(path, fields):
    """Read the selected memory counters from a Linux procfs file, in bytes."""
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return {}
    result = {}
    for line in lines:
        field, _, raw = line.partition(":")
        if field in fields:
            value, unit = raw.split()
            if unit == "kB":
                result[fields[field]] = int(value) * 1024
    return result


def memory_point():
    # ru_maxrss can carry the launcher's high-water mark across exec on Linux.
    # VmHWM describes this address space. smaps_rollup walks its mappings.
    point = {"rss": PROCESS.memory_info().rss}
    if sys.platform == "linux":
        point.update(proc_kib("/proc/self/status", {"VmHWM": "vm_hwm", "VmRSS": "vm_rss"}))
        point.update(proc_kib("/proc/self/smaps_rollup", {"Rss": "smaps_rss", "Pss": "pss"}))
    return point


def file_bytes(root):
    # Include the SQLite database, journals, checkpoint pairs, graph files
    # and still-open unlinked staging files on Linux.
    files = {}
    for base, _, names in os.walk(root):
        for name in names:
            try:
                info = os.stat(os.path.join(base, name))
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                files[info.st_dev, info.st_ino] = (info.st_size, info.st_blocks * 512)
    anonymous = 0
    if sys.platform == "linux":
        for fd in os.listdir("/proc/self/fd"):
            path = "/proc/self/fd/" + fd
            try:
                link = os.readlink(path)
                if not link.endswith(" (deleted)"):
                    continue
                info = os.stat(path)
            except OSError:
                continue
            if (info.st_dev, info.st_ino) not in files and stat.S_ISREG(info.st_mode):
                anonymous += info.st_size
                files[info.st_dev, info.st_ino] = (info.st_size, info.st_blocks * 512)
    elif APPLE:
        # Darwin exposes descriptors via /dev/fd. An unlinked rebuild staging
        # file has no path left to discover with a directory walk.
        try:
            descriptors = os.listdir("/dev/fd")
        except OSError:
            descriptors = []
        for fd in descriptors:
            if fd in {"0", "1", "2"}:
                continue
            try:
                info = os.fstat(int(fd))
            except (OSError, ValueError):
                continue
            key = (info.st_dev, info.st_ino)
            if info.st_nlink == 0 and stat.S_ISREG(info.st_mode) and key not in files:
                anonymous += info.st_size
                files[key] = (info.st_size, info.st_blocks * 512)
    return sum(v[0] for v in files.values()), sum(v[1] for v in files.values()), anonymous


def host():
    cpu = platform.processor()
    if sys.platform == "linux":
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.partition(":")[2].strip()
                break
    return {
        "os_release": platform.release(),
        "cpu": cpu,
        "logical_cores": os.cpu_count(),
        "ram_bytes": psutil.virtual_memory().total,
        "energy_counter": "proc_pid_rusage v6 ri_energy_nj" if APPLE and apple_counters() else None,
    }


class Meter:
    def __init__(self, root, model_bytes):
        self.root = root
        self.model_bytes = model_bytes
        self.stop = threading.Event()
        self.peak = self.allocated = self.samples = self.anonymous = 0
        self.interval = 0.02
        self.max_gap = 0.0
        self.memory = []
        self.memory_peak = {}
        self.guard = threading.Lock()
        self.thread = threading.Thread(target=self._observe, daemon=True)

    def record_memory(self, boundary):
        point = memory_point()
        for field, value in point.items():
            self.memory_peak[field] = max(self.memory_peak.get(field, 0), value)
        if boundary:
            self.memory.append({"elapsed_s": time.perf_counter() - self.start_time, **point})

    def sample(self):
        with self.guard:
            now = time.perf_counter()
            self.max_gap = max(self.max_gap, now - self.last)
            self.last = now
            # Replay explicitly samples at build, epoch ends and finish. Save those
            # readings, and fold intervening samples into the per-counter maxima.
            self.record_memory(threading.current_thread() is not self.thread)
            size, alloc, anon = file_bytes(self.root)
            self.peak = max(self.peak, size)
            self.allocated = max(self.allocated, alloc)
            self.anonymous = max(self.anonymous, anon)
            self.samples += 1
            return size, alloc

    def _observe(self):
        while not self.stop.wait(self.interval):
            self.sample()

    def start(self):
        self.start_rss = PROCESS.memory_info().rss
        self.last = self.start_time = time.perf_counter()
        self.record_memory(True)
        self.first = counters()
        self.thread.start()

    def finish(self):
        self.stop.set()
        self.thread.join()
        size, alloc = self.sample()
        return {
            "elapsed_s": time.perf_counter() - self.start_time,
            "counter_delta": change(self.first, counters()),
            "rss_start": self.start_rss,
            "rss_steady": PROCESS.memory_info().rss,
            "rss_peak": peak_rss(),
            "memory_peak": self.memory_peak,
            "engine_commit": os.environ.get("LIVEINDEX_ENGINE_COMMIT"),
            "memory_phases": self.memory,
            "model_bytes": self.model_bytes,
            "storage_peak": self.peak,
            "storage_steady": size,
            "allocated_peak": self.allocated,
            "allocated_steady": alloc,
            "open_deleted_peak": self.anonymous,
            "inclusive_peak": None if self.model_bytes is None else self.peak + self.model_bytes,
            "inclusive_steady": None if self.model_bytes is None else size + self.model_bytes,
            "file_samples": self.samples,
            "target_sample_ms": 1000 * self.interval,
            "largest_sample_gap_ms": 1000 * self.max_gap,
        }
