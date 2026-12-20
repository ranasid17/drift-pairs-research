"""Options v1 row contracts, separate from the frozen equity registry."""
from jsonschema import Draft202012Validator

from .schemas import ContractError, FORMATS
from .storage.store import canonical, digest

TEXT = {"type": "string", "minLength": 1}
DATE = {"type": "string", "format": "date"}
DECIMAL = {"type": "string", "format": "decimal28-12"}
COUNT = {"type": "integer", "minimum": 0}
TICKER = {"type": "string", "pattern": "^O:[A-Z][A-Z0-9.\\-]{0,15}[0-9]{6}[CP][0-9]{8}$"}


def nullable(field):
    return {"anyOf": [field, {"type": "null"}]}


# A terms hash versions a provider ticker when its deliverable or terms change.
TERMS = {
    "ticker": TICKER, "underlying": {"type": "string", "pattern": "^[A-Z0-9]{1,10}(?:[.\\-][A-Z0-9]{1,5})?$"},
    "expiration": DATE, "right": {"enum": ["call", "put"]}, "strike": DECIMAL,
    "exercise_style": nullable(TEXT), "shares_per_contract": nullable(DECIMAL),
    "additional_underlyings": nullable({"type": "array", "items": {"type": "object"}}),
    "correction": nullable(COUNT),
}
FIELDS = {
    "option_contracts": {"contract_id": TEXT, **TERMS},
    "option_listings": {"session": DATE, "ticker": TICKER, "contract_id": TEXT},
    "option_daily_bars": {
        "session": DATE, "contract_id": TEXT, "timestamp_ms": COUNT,
        "adjusted": {"const": False}, "open": DECIMAL, "high": DECIMAL,
        "low": DECIMAL, "close": DECIMAL, "volume_contracts": COUNT,
        "vwap": nullable(DECIMAL), "trade_count": nullable(COUNT),
    },
    "option_coverage": {
        "session": DATE, "ticker": TICKER,
        "status": {"enum": ["observed", "no_bar_returned", "not_listed",
                            "not_entitled", "incomplete"]},
    },
    "option_adjustments": {
        "effective_date": DATE, "before_id": TEXT, "after_id": TEXT,
        "strike_divisor": DECIMAL, "contract_factor": DECIMAL,
        "premium_multiplier": DECIMAL, "deliverable": TEXT, "memo": TEXT,
    },
}
KEYS = {
    "option_contracts": ("contract_id",),
    "option_listings": ("session", "ticker"),
    "option_daily_bars": ("session", "contract_id"),
    "option_coverage": ("session", "ticker"),
    "option_adjustments": ("effective_date", "before_id", "after_id"),
}


def validator(fields):
    properties = {"schema_version": {"type": "integer", "const": 1},
                  "snapshot_id": TEXT, "source_ref": TEXT, **fields}
    return Draft202012Validator({
        "type": "object", "properties": properties, "required": list(properties),
        "additionalProperties": False,
    }, format_checker=FORMATS)


VALIDATORS = {name: validator(fields) for name, fields in FIELDS.items()}


def validate_table(name, rows):
    """Validate one acquisition, with primary keys scoped to its snapshot."""
    seen = set()
    for row in rows:
        if not VALIDATORS[name].is_valid(row):
            raise ContractError("Invalid option row.")
        key = (row["snapshot_id"], *(row[field] for field in KEYS[name]))
        if key in seen:
            raise ContractError("Duplicate option key.")
        seen.add(key)
        if name == "option_contracts":
            terms = {field: row[field] for field in TERMS}
            if row["contract_id"] != digest(canonical(terms)):
                raise ContractError("Contract identity mismatch.")
