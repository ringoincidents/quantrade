"""Offline Chart Lab seam: existing Vault -> existing workstation chart spec.

Synthetic fixture only. No provider, registry grant, inference, account, order,
deployment or G0 authority. Run with repo root and Vault directory on PYTHONPATH.
"""
from feature_bridge import build_bundle, select_bars
from indicators import LIBRARY_VERSION, INDICATOR_CATALOG, sma, ema, rsi_wilder, atr_wilder, ma_geometry
from quantrade.institutional.chart_workstation import TechnicalEngine

VERSION = "chart_lab_vault_seam.v1"
DEFINITIONS = {
    "SMA": "SMA:v1",
    "EMA": "EMA:SMA_SEED:v1",
    "RSI": "RSI:WILDER_NEUTRAL_FLAT:v1",
    "ATR": "ATR:WILDER:v1",
    "MA_GEOMETRY": "MA_GEOMETRY:MEAN_NORMALIZED:v1",
}

def build_chart_lab_fixture(db, dataset_id, as_of, plan):
    """One consistent SQLite read transaction; reject non-fixture data."""
    if db.in_transaction:
        raise ValueError("CALLER_TRANSACTION_ACTIVE")
    db.execute("BEGIN")
    try:
        bundle = build_bundle(db, dataset_id, as_of, plan, mode="SYNTHETIC")
        _, _, rows = select_bars(db, dataset_id, as_of, plan, mode="SYNTHETIC")
        bars = [{"timestamp": b["session"], **{k: b[k] for k in
                 ("open", "high", "low", "close", "volume")}} for b in rows]
        closes = [b["close"] for b in bars]
        highs = [b["high"] for b in bars]
        lows = [b["low"] for b in bars]
        overlays = {f"SMA_{n}": sma(closes, n) for n in (5, 20, 60, 200)}
        panels = {
            "EMA_12": ema(closes, 12),
            "RSI_14": rsi_wilder(closes, 14),
            "ATR_14": atr_wilder(highs, lows, closes, 14),
            "MA_GEOMETRY_5_20_60": ma_geometry(closes, (5, 20, 60), 5),
        }
        chart = TechnicalEngine.chart_spec({
            "symbol": bundle["asset_id"], "timeframe": "D",
            "bars": bars, "overlays": overlays,
        })
        return {
            "schema": VERSION, "mode": "SYNTHETIC", "chart": chart,
            "panels": panels, "evidence": bundle,
            "library_version": LIBRARY_VERSION,
            "indicator_definitions": {
                name: {"id": ident, **INDICATOR_CATALOG[ident]}
                for name, ident in DEFINITIONS.items()
            },
            "g0_approved": False, "decision_authorized": False,
            "order_authorized": False, "external_ai_authorized": False,
        }
    finally:
        db.rollback()
