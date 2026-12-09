"""Conservative metadata gate for the initial US equity and ETF experiment."""

from backend.data.models import AssetType, Instrument

# Yahoo Finance exchange identifiers for US listing venues. Exchange metadata
# is supplied by the import request today, so this is a gate, not verification.
US_EXCHANGE_IDENTIFIERS = frozenset(
    {
        "ASE",
        "BATS",
        "BTS",
        "CBOE",
        "NASDAQ",
        "NASDAQCM",
        "NASDAQGM",
        "NASDAQGS",
        "NCM",
        "NGM",
        "NMS",
        "NYQ",
        "NYSE",
        "NYSEARCA",
        "NYSEAMERICAN",
        "PCX",
    }
)


def experiment_eligibility_reason(instrument: Instrument) -> str | None:
    """Return why metadata is insufficient for the experiment, or None if eligible.

    The check deliberately uses asset class, explicit USD currency, and a known
    US venue. It cannot prove a real listing because callers can enter metadata.
    """
    if instrument.asset_type not in {AssetType.STOCK, AssetType.ETF}:
        return "Only equities and ETFs are in the initial experiment."
    if (instrument.currency or "").strip().upper() != "USD":
        return "USD listing currency is required; currency is missing or unsupported."
    exchange = "".join(
        character
        for character in (instrument.exchange or "").upper().strip()
        if character.isalnum()
    )
    if exchange not in US_EXCHANGE_IDENTIFIERS:
        return (
            "A recognized US listing venue is required; exchange is missing "
            "or unsupported."
        )
    return None


def require_experiment_eligible(instrument: Instrument) -> None:
    reason = experiment_eligibility_reason(instrument)
    if reason:
        raise ValueError(f"{instrument.symbol} is not eligible: {reason}")
