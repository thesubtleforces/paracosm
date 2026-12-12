"""Per-table queues: order within a table, parallelism across tables."""

from __future__ import annotations

import threading
import time

from paracosm.core.queues import TableQueues


def test_one_table_runs_in_order_and_never_twice_at_once() -> None:
    queues = TableQueues(workers=8)
    keys = [f"table-{i}" for i in range(6)]
    seen: dict[str, list[int]] = {k: [] for k in keys}
    running: dict[str, int] = {k: 0 for k in keys}
    overlaps: list[str] = []
    guard = threading.Lock()

    def work(key: str, n: int) -> None:
        with guard:
            running[key] += 1
            if running[key] > 1:
                overlaps.append(key)
        time.sleep(0.0005)
        seen[key].append(n)
        with guard:
            running[key] -= 1

    for n in range(120):
        for key in keys:
            queues.submit(key, lambda key=key, n=n: work(key, n))
    assert queues.join(timeout=30)
    queues.shutdown()
    assert overlaps == []
    for key in keys:
        assert seen[key] == list(range(120))


def test_different_tables_run_at_the_same_time() -> None:
    queues = TableQueues(workers=4)
    together = threading.Barrier(3, timeout=5)

    def meet() -> bool:
        together.wait()  # only passes if three tables are inside at once
        return True

    futures = [queues.submit(f"t{i}", meet) for i in range(3)]
    assert all(f.result(timeout=5) for f in futures)
    queues.shutdown()


def test_a_failure_does_not_stop_the_queue() -> None:
    queues = TableQueues(workers=2)

    def boom() -> None:
        raise RuntimeError("one bad turn")

    first = queues.submit("t", boom)
    second = queues.submit("t", lambda: "still here")
    assert isinstance(first.exception(timeout=5), RuntimeError)
    assert second.result(timeout=5) == "still here"
    assert queues.join(timeout=5)
    assert queues.pending() == 0 and not queues.busy()
    queues.shutdown()


def test_a_busy_table_does_not_starve_the_others() -> None:
    queues = TableQueues(workers=1)
    order: list[str] = []
    for _ in range(5):
        queues.submit("busy", lambda: order.append("busy"))
    queues.submit("quiet", lambda: order.append("quiet"))
    assert queues.join(timeout=5)
    queues.shutdown()
    assert order.index("quiet") < 4  # it did not wait for all five of the busy table's turns
