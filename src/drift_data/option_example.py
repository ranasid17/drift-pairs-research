"""Fictional TEST trade files and explicit selection evidence."""
from dataclasses import replace

from .option_csv import KEY, PRICES
from .schemas import ContractError
from .storage.store import canonical


# Evidence v1 assigns both revisions the same 100-share American contract.
SYNTHETIC_TERMS = ("TEST/v1", 100, "american", None)


def examples():
    for version in ("A", "B", "prices only"):
        prices = [",".join(PRICES)]
        listings = [",".join(KEY)]
        outcomes = {}
        states = ["observed"] * 5 + ["no_bar_returned", "not_entitled", "interrupted"]
        if version == "B":
            states[-1] = "observed"
        for i, state in enumerate(states):
            day = "2025-01-02" if i < 4 else "2025-01-03"
            right = "put" if i % 2 else "call"
            strike = 95 if i % 4 < 2 else 100
            key = f"TEST,{day},2025-01-17,{right},{strike}"
            listings.append(key)
            outcomes[key] = state
            if state == "observed":
                close = "6.15" if version == "B" and i == 0 else "6.10"
                prices.append(f"{key},6.00,6.50,5.80,{close},{12+i}")
        evidence = {"version": 1, "label": "Synthetic " + version}
        files = {"prices": "\n".join(prices).encode()}
        if version != "prices only":
            evidence["selected"] = outcomes
            files["listings"] = "\n".join(listings).encode()
        files["evidence"] = canonical(evidence)
        yield files


def apply_evidence(dataset, evidence):
    if evidence["version"] != 1:
        raise ContractError("Unknown evidence version.")
    dataset = replace(dataset, source=evidence["label"])
    if "selected" not in evidence:
        return dataset
    outcomes = evidence["selected"]
    rows = []
    keys = set()
    for row in dataset.rows:
        key = ",".join(str(getattr(row.key, field)) for field in KEY)
        state = outcomes.get(key)
        if (not row.listing_ref or key in keys or
                state not in ("observed", "no_bar_returned", "not_entitled", "interrupted")
                or (state == "observed") != bool(row.bar)):
            raise ContractError("Selection and observation disagree.")
        keys.add(key)
        rows.append(replace(row, request_status=state, request_ref="selected/" + key))
    if keys != outcomes.keys():
        raise ContractError("Unlinked selected contract.")
    return replace(dataset, rows=tuple(rows), selection=canonical(evidence))
