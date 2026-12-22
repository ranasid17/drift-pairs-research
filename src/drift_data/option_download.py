"""Durable daily jobs. One verified evidence snapshot per listed contract day."""
from uuid import uuid4

from .acquisition.plan import identifier
from .option_plan import load_plan, selection_for
from .options import acquire
from .provider.doctor import atomic
from .provider.errors import FailureCode, ProviderError
from .provider.sanitize import decode
from .storage.store import Store, StorageError, canonical, _seal

SUCCESS = {"observed", "empty"}


def job_path(root, job):
    return root / "options" / "jobs" / identifier(job, 32)


def persist(root, state):
    atomic(job_path(root, state["job"]) / "state.json", canonical(_seal(state)))


def read_job(store, job):
    state = store._read(job_path(store.root, job) / "state.json")
    state.pop("manifest_hash")
    plan = load_plan(store, state["plan"])
    if state["job"] != job or len(state["results"]) != len(plan["tasks"]):
        raise StorageError("Option job mismatch.")
    return plan, state


def verified_body(store, task, result, *, receipts=None):
    selection = selection_for(task)
    pages = store.read_snapshot(identifier(result["snapshot"], 32), receipts=receipts)
    if set(pages) != {selection.partition} or len(pages[selection.partition]) != 1:
        raise StorageError("Daily evidence mismatch.")
    body = pages[selection.partition][0]
    payload = decode(body)
    rows = payload.get("results") or []
    if (payload.get("ticker") != task["ticker"] or payload.get("adjusted") is not False
            or len(rows) != int(result["status"] == "observed")):
        raise StorageError("Daily evidence conflict.")
    return body


def start(root, plan_id, *, reuse=None):
    store = Store(root)
    plan = load_plan(store, plan_id)
    cache = {}
    if reuse:
        previous, state = read_job(store, reuse)
        for task, result in zip(previous["tasks"], state["results"], strict=True):
            if result and result["status"] in SUCCESS:
                verified_body(store, task, result)
                cache[canonical(task)] = result
    job = uuid4().hex
    state = {"version": 1, "job": job, "plan": plan_id, "reuse": reuse,
             "status": "paused", "results": [cache.get(canonical(t)) for t in plan["tasks"]]}
    if all(state["results"]):
        state["status"] = "complete"
    persist(root, state)
    return summary(state)


def summary(state):
    failures = [r["status"] for r in state["results"] if r and r["status"] not in SUCCESS]
    return {"job": state["job"], "plan": state["plan"], "status": state["status"],
            "failures": failures,
            "completed": sum(bool(r and r["status"] in SUCCESS) for r in state["results"]),
            "total": len(state["results"])}


def cancel(root, job):
    store = Store(root)
    # A running worker releases the state lock during each HTTPS request.
    with store._lock("option-state", identifier(job, 32)):
        _, state = read_job(store, job)
        if state["status"] != "complete":
            state["status"] = "cancelled"
            persist(root, state)
        return summary(state)


def run(root, job, *, online=False, limit=20, credential=None, adapter=None, share_dispatch=True):
    if online is not True:
        raise ProviderError(FailureCode.OFFLINE)
    if not 1 <= limit <= 480:
        raise ValueError("Invalid batch size.")
    store = Store(root)
    with store._lock("option-run", identifier(job, 32)):
        plan, state = read_job(store, job)
        path = job_path(root, job) / "state.json"
        if state["status"] == "cancelled":
            raise StorageError("Cancelled job.")
        pending = []
        for index, task in enumerate(plan["tasks"]):
            result = state["results"][index]
            if result and result["status"] in SUCCESS:
                verified_body(store, task, result)
            else:
                pending.append(index)
        for index in pending[:limit]:
            current = store._read(path)
            if current["status"] == "cancelled":
                return summary(current)
            result = acquire(root, selection_for(plan["tasks"][index]), online=True,
                             credential=credential, adapter=adapter, share_dispatch=share_dispatch)
            with store._lock("option-state", job):
                current = store._read(path)
                if current["status"] == "cancelled":
                    return summary(current)
                state["results"][index] = result
                failed = result["status"] not in SUCCESS
                state["status"] = "incomplete" if failed else "paused"
                persist(root, state)
            if failed:
                return summary(state)
        with store._lock("option-state", job):
            latest = store._read(path)
            if latest["status"] == "cancelled":
                return summary(latest)
            if len(pending) <= limit:
                state["status"] = "complete"
                persist(root, state)
        return summary(state)
