"""Bounded Linux subprocesses with wall time, wait4 metrics and raw logs."""
import math
import os
from pathlib import Path
import resource
import select
import signal
import subprocess
import time

LOG_AND_PROOF_LIMIT_BYTES = 128 * 1024**2


def launch_process(argv, directory, stem, timeout, memory_bytes, cpu=None, *, cwd=None,
                   file_bytes=LOG_AND_PROOF_LIMIT_BYTES, env=None):
    def configure_child():
        if cpu is not None:
            os.sched_setaffinity(0, {cpu})
        if memory_bytes is not None:
            resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
        resource.setrlimit(resource.RLIMIT_FSIZE, (file_bytes, file_bytes))
        cpu_seconds = math.ceil(timeout)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    stdout = Path(directory) / f"{stem}.stdout"
    stderr = Path(directory) / f"{stem}.stderr"
    result = {"argv": [str(arg) for arg in argv], "stdout": stdout.name, "stderr": stderr.name,
              "wall_seconds": None, "cpu_seconds": None, "peak_rss_kib": None,
              "exit_code": None, "timed_out": False, "launch_error": None}
    if cwd is not None:
        result["cwd"] = str(cwd)
    if env is not None:
        result["environment_overrides"] = env
    with stdout.open("wb") as output, stderr.open("wb") as errors:
        started_ns = time.monotonic_ns()
        start = started_ns / 1_000_000_000
        result["started_monotonic_ns"] = started_ns
        try:
            proc = subprocess.Popen(result["argv"], stdin=subprocess.DEVNULL, stdout=output,
                                    stderr=errors, cwd=cwd, start_new_session=True, preexec_fn=configure_child,
                                    env={**os.environ, **env} if env is not None else None)
        except (OSError, subprocess.SubprocessError) as error:
            result.update(launch_error=str(error), wall_seconds=time.monotonic() - start)
            return None, result, start
    return proc, result, start


def reap_process(proc, result, start):
    # Keep the leader unreaped until cleanup so its process-group ID cannot be reused.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    _, status, usage = os.wait4(proc.pid, 0)
    proc.returncode = os.waitstatus_to_exitcode(status)
    result.update(exit_code=proc.returncode, wall_seconds=time.monotonic() - start,
                  cpu_seconds=usage.ru_utime + usage.ru_stime, peak_rss_kib=usage.ru_maxrss)


def execute(argv, directory, stem, timeout, memory_bytes, cpu=None, *, cwd=None,
            file_bytes=LOG_AND_PROOF_LIMIT_BYTES, env=None):
    proc, result, start = launch_process(argv, directory, stem, timeout, memory_bytes, cpu, cwd=cwd,
                                         file_bytes=file_bytes, env=env)
    if proc is None:
        return result
    try:
        pidfd = os.pidfd_open(proc.pid)
        try:
            poll = select.poll()
            poll.register(pidfd, select.POLLIN)
            remaining_ms = max(0, math.ceil((start + timeout - time.monotonic()) * 1000))
            finished = bool(poll.poll(remaining_ms))
            result["timed_out"] = not finished or time.monotonic() - start > timeout
        finally:
            os.close(pidfd)
    finally:
        reap_process(proc, result, start)
    return result
