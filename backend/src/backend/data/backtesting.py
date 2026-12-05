"""Deterministic daily-bar backtesting over immutable research inputs."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date
from math import floor, isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.data.indicators import ema, macd, rsi, sma
from backend.data.models import Candle, CandleInterval, PriceBasis
from backend.data.research import DatasetSnapshot, canonical_json
from backend.data.strategies import (
    RuleCondition,
    RuleGroup,
    RuleLogic,
    RuleOperator,
    RuleValue,
    StrategyDefinition,
    StrategyDirection,
)

ENGINE_VERSION = "daily-long-v1"


@dataclass(frozen=True, slots=True)
class SimulatedFill:
    price: float
    quantity: float
    fee: float
    slippage: float
    cash_delta: float


def simulated_fill(
    side: Literal["buy", "sell"],
    candle_open: float,
    quantity: float,
    fee_rate: float,
    slippage_rate: float,
) -> SimulatedFill:
    """Apply the shared next-open fee/slippage convention to a simulated fill."""
    if (
        not all(
            isfinite(value)
            for value in (candle_open, quantity, fee_rate, slippage_rate)
        )
        or candle_open <= 0
        or quantity <= 0
        or fee_rate < 0
        or slippage_rate < 0
    ):
        raise ValueError("Invalid simulated fill inputs")
    price = candle_open * (1 + slippage_rate if side == "buy" else 1 - slippage_rate)
    if price <= 0:
        raise ValueError("Simulated fill price must be positive")
    notional = quantity * price
    fee = notional * fee_rate
    slippage = quantity * abs(price - candle_open)
    cash_delta = -(notional + fee) if side == "buy" else notional - fee
    return SimulatedFill(price, quantity, fee, slippage, cash_delta)


class BacktestConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    initial_capital: float = Field(gt=0)
    sizing_mode: Literal["fixed_quantity", "equity_fraction"]
    sizing_value: float = Field(gt=0)
    fee_bps: float = Field(ge=0)
    slippage_bps: float = Field(ge=0, lt=10_000)
    quantity_precision: int = Field(ge=0, le=8)

    @model_validator(mode="after")
    def finite_values(self) -> BacktestConfiguration:
        for key in ("initial_capital", "sizing_value", "fee_bps", "slippage_bps"):
            if not isfinite(getattr(self, key)):
                raise ValueError(f"{key} must be finite")
        if self.sizing_mode == "equity_fraction" and self.sizing_value > 1:
            raise ValueError("equity_fraction sizing_value cannot exceed 1")
        return self


class BacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: int = Field(gt=0)
    strategy_id: int = Field(gt=0)
    strategy_revision: int = Field(gt=0)
    configuration: BacktestConfiguration


class BacktestTrade(BaseModel):
    entry_date: date
    exit_date: date
    quantity: float
    entry_price: float
    exit_price: float
    entry_fee: float
    exit_fee: float
    estimated_slippage_cost: float
    net_realized_pnl: float
    holding_period_bars: int


class OpenPosition(BaseModel):
    entry_date: date
    quantity: float
    entry_price: float
    entry_fee: float
    mark_price: float
    market_value: float
    unrealized_pnl: float


class BacktestResults(BaseModel):
    engine_version: str
    snapshot_hash: str
    strategy_definition_hash: str
    price_basis: PriceBasis
    price_basis_label: str
    initial_equity: float
    final_equity: float
    available_cash: float
    absolute_return: float
    percentage_return: float
    benchmark_final_equity: float
    benchmark_absolute_return: float
    benchmark_percentage_return: float
    maximum_drawdown: float
    completed_trade_count: int
    realized_pnl: float
    win_rate: float | None
    average_winning_trade: float | None
    average_losing_trade: float | None
    profit_factor: float | None
    average_holding_period_bars: float | None
    fees_paid: float
    estimated_slippage_cost: float
    equity_curve: list[dict[str, float | date]]
    drawdown_curve: list[dict[str, float | date]]
    completed_trades: list[BacktestTrade]
    open_position: OpenPosition | None
    unfilled_final_signal: Literal["buy", "sell"] | None
    warmup_evaluation_count: int
    unevaluable_evaluation_count: int
    warnings: list[str]


class BacktestValidationError(ValueError):
    pass


def _series(candles: list[Candle], condition: RuleCondition) -> list[float | None]:
    closes = [c.close for c in candles]
    params = condition.parameters
    if condition.value == RuleValue.CLOSE:
        return closes
    if condition.value == RuleValue.SMA:
        return sma(closes, params["period"])
    if condition.value == RuleValue.EMA:
        return ema(closes, params["period"])
    if condition.value == RuleValue.RSI:
        return rsi(closes, params["period"])
    line, signal, histogram = macd(
        closes, params["fast_period"], params["slow_period"], params["signal_period"]
    )
    return {
        RuleValue.MACD: line,
        RuleValue.MACD_SIGNAL: signal,
        RuleValue.MACD_HISTOGRAM: histogram,
    }[condition.value]


def _condition(
    condition: RuleCondition, values: list[float | None], index: int
) -> bool | None:
    current = values[index]
    previous = values[index - 1] if index else None
    if current is None or not isfinite(current):
        return None
    op = condition.operator
    threshold = condition.threshold
    if op in (RuleOperator.CROSSES_ABOVE, RuleOperator.CROSSES_BELOW):
        if previous is None or not isfinite(previous):
            return None
        if op == RuleOperator.CROSSES_ABOVE:
            return previous <= threshold and current > threshold
        return previous >= threshold and current < threshold
    return {
        RuleOperator.GREATER_THAN: current > threshold,
        RuleOperator.LESS_THAN: current < threshold,
        RuleOperator.GREATER_THAN_OR_EQUAL: current >= threshold,
        RuleOperator.LESS_THAN_OR_EQUAL: current <= threshold,
    }[op]


def _group(group: RuleGroup, indexed: list[list[float | None]], i: int) -> bool | None:
    outcomes = [
        _condition(c, values, i)
        for c, values in zip(group.conditions, indexed, strict=True)
    ]
    if group.logic == RuleLogic.ALL:
        if False in outcomes:
            return False
        return True if all(value is True for value in outcomes) else None
    if True in outcomes:
        return True
    return False if all(value is False for value in outcomes) else None


def _count_unevaluable(
    group: RuleGroup, indexed: list[list[float | None]], i: int
) -> tuple[int, int]:
    missing = 0
    warmup = 0
    for condition, values in zip(group.conditions, indexed, strict=True):
        if _condition(condition, values, i) is None:
            missing += 1
            if values[i] is None or (
                condition.operator
                in (RuleOperator.CROSSES_ABOVE, RuleOperator.CROSSES_BELOW)
                and (i == 0 or values[i - 1] is None)
            ):
                warmup += 1
    return missing, warmup


def _round_quantity(quantity: float, precision: int) -> float:
    factor = 10**precision
    return floor(quantity * factor + 1e-10) / factor


def run_backtest(
    snapshot: DatasetSnapshot,
    strategy: StrategyDefinition,
    configuration: BacktestConfiguration,
) -> BacktestResults:
    manifest = snapshot.manifest
    candles = list(manifest.candles)
    if not candles:
        raise BacktestValidationError("Snapshot contains no candles")
    if (
        len(manifest.instrument_ids) != 1
        or len({c.instrument_id for c in candles}) != 1
    ):
        raise BacktestValidationError("Backtesting requires exactly one instrument")
    if strategy.direction != StrategyDirection.LONG:
        raise BacktestValidationError("Only long-direction strategies are supported")
    if (
        strategy.interval != CandleInterval.DAILY
        or manifest.interval != CandleInterval.DAILY
    ):
        raise BacktestValidationError(
            "Backtesting requires daily strategy and snapshot data"
        )
    if strategy.price_basis != manifest.price_basis:
        raise BacktestValidationError("Strategy and snapshot price basis must match")
    if any(
        c.interval != CandleInterval.DAILY or c.session_date is None for c in candles
    ):
        raise BacktestValidationError("Snapshot contains non-daily candles")
    candles.sort(key=lambda c: c.session_date or date.min)
    dates = [c.session_date for c in candles]
    if any(dates[i] >= dates[i + 1] for i in range(len(dates) - 1)):
        raise BacktestValidationError(
            "Snapshot candle dates must be unique and ordered"
        )
    try:
        for candle in candles:
            if not all(
                isfinite(v) and v > 0
                for v in (candle.open, candle.high, candle.low, candle.close)
            ):
                raise BacktestValidationError("Snapshot contains invalid OHLC values")
            if candle.high < max(
                candle.open, candle.close, candle.low
            ) or candle.low > min(candle.open, candle.close, candle.high):
                raise BacktestValidationError(
                    "Snapshot contains inconsistent OHLC values"
                )
    except TypeError as error:
        raise BacktestValidationError(
            "Snapshot contains invalid OHLC values"
        ) from error

    warnings = [f"Snapshot warning: {w.code}: {w.message}" for w in manifest.warnings]
    warnings.append("Session completeness is unverified; gaps are not synthesized.")
    if manifest.price_basis == PriceBasis.ADJUSTED:
        warnings.append(
            "Adjusted-price research simulation; adjusted OHLC may not be "
            "executable historical prices."
        )
    if len(candles) > 1 and (manifest.start < dates[0] or manifest.end > dates[-1]):
        warnings.append(
            "Observed candles do not span the full requested snapshot date range."
        )

    entry_series = [_series(candles, c) for c in strategy.entry.conditions]
    exit_series = [_series(candles, c) for c in strategy.exit.conditions]
    cash = configuration.initial_capital
    quantity = 0.0
    entry_date: date | None = None
    entry_price = entry_fee = entry_slippage = 0.0
    entry_bar = 0
    pending: Literal["buy", "sell"] | None = None
    unfilled: Literal["buy", "sell"] | None = None
    trades: list[BacktestTrade] = []
    equity_curve: list[dict[str, float | date]] = []
    drawdown_curve: list[dict[str, float | date]] = []
    peak = configuration.initial_capital
    fees_paid = slippage_total = 0.0
    warmup_count = unevaluable_count = 0
    fee_rate = configuration.fee_bps / 10_000
    slip_rate = configuration.slippage_bps / 10_000

    for i, candle in enumerate(candles):
        day = candle.session_date
        assert day is not None
        if pending == "buy" and quantity == 0:
            px = candle.open * (1 + slip_rate)
            equity_at_open = cash
            budget = min(
                cash,
                equity_at_open * configuration.sizing_value
                if configuration.sizing_mode == "equity_fraction"
                else px * configuration.sizing_value * (1 + fee_rate),
            )
            qty = (
                equity_at_open * configuration.sizing_value / px
                if configuration.sizing_mode == "equity_fraction"
                else configuration.sizing_value
            )
            qty = min(qty, budget / (px * (1 + fee_rate)))
            qty = _round_quantity(qty, configuration.quantity_precision)
            if qty > 0:
                fill = simulated_fill("buy", candle.open, qty, fee_rate, slip_rate)
                px, fee, slip = fill.price, fill.fee, fill.slippage
                cash += fill.cash_delta
                if cash < -1e-8:
                    raise ArithmeticError("Purchase exceeded available cash")
                cash = max(cash, 0.0)
                quantity = qty
                entry_date, entry_price, entry_fee = day, px, fee
                entry_slippage, entry_bar = slip, i
                fees_paid += fee
                slippage_total += slip
            else:
                warnings.append(
                    f"Buy order on {day} could not meet quantity precision "
                    "and available cash."
                )
        elif pending == "sell" and quantity > 0:
            fill = simulated_fill("sell", candle.open, quantity, fee_rate, slip_rate)
            px, fee, slip = fill.price, fill.fee, fill.slippage
            cash += fill.cash_delta
            gross = quantity * (px - entry_price)
            net = gross - entry_fee - fee
            trades.append(
                BacktestTrade(
                    entry_date=entry_date or day,
                    exit_date=day,
                    quantity=quantity,
                    entry_price=entry_price,
                    exit_price=px,
                    entry_fee=entry_fee,
                    exit_fee=fee,
                    estimated_slippage_cost=entry_slippage + slip,
                    net_realized_pnl=net,
                    holding_period_bars=i - entry_bar + 1,
                )
            )
            fees_paid += fee
            slippage_total += slip
            quantity = 0.0
            entry_date = None
        pending = None

        market_value = quantity * candle.close
        equity = cash + market_value
        peak = max(peak, equity)
        dd = (equity / peak - 1) if peak else 0.0
        equity_curve.append(
            {
                "date": day,
                "equity": equity,
                "available_cash": cash,
                "position_market_value": market_value,
                "exposure_pct": market_value / equity if equity else 0.0,
            }
        )
        drawdown_curve.append({"date": day, "drawdown": dd})

        entry = _group(strategy.entry, entry_series, i)
        exit_ = _group(strategy.exit, exit_series, i)
        for group, indexed in (
            (strategy.entry, entry_series),
            (strategy.exit, exit_series),
        ):
            missing, warmup = _count_unevaluable(group, indexed, i)
            unevaluable_count += missing
            warmup_count += warmup
        if quantity > 0:
            if exit_ is True:
                pending = "sell"
        elif entry is True:
            pending = "buy"
        if pending is not None and i == len(candles) - 1:
            unfilled = pending

    open_position = None
    if quantity > 0:
        last = candles[-1]
        mark = last.close
        open_position = OpenPosition(
            entry_date=entry_date or last.session_date or date.min,
            quantity=quantity,
            entry_price=entry_price,
            entry_fee=entry_fee,
            mark_price=mark,
            market_value=quantity * mark,
            unrealized_pnl=quantity * (mark - entry_price) - entry_fee,
        )
    final_equity = cash + (quantity * candles[-1].close)
    gross_wins = [t.net_realized_pnl for t in trades if t.net_realized_pnl > 0]
    gross_losses = [t.net_realized_pnl for t in trades if t.net_realized_pnl < 0]

    # Benchmark is buy-and-hold: invest at first open, mark at final close.
    first_open = candles[0].open * (1 + slip_rate)
    benchmark_qty = _round_quantity(
        configuration.initial_capital / (first_open * (1 + fee_rate)),
        configuration.quantity_precision,
    )
    benchmark_fee = benchmark_qty * first_open * fee_rate
    benchmark_slip = benchmark_qty * (first_open - candles[0].open)
    benchmark_exit = candles[-1].close * (1 - slip_rate)
    benchmark_exit_fee = benchmark_qty * benchmark_exit * fee_rate
    benchmark_final = (
        configuration.initial_capital
        - benchmark_qty * first_open
        - benchmark_fee
        + benchmark_qty * benchmark_exit
        - benchmark_exit_fee
    )
    benchmark_costs = benchmark_qty * (candles[-1].close - benchmark_exit)
    if benchmark_slip < 0 or benchmark_costs < 0:  # defensive
        raise ArithmeticError("Invalid benchmark slippage")
    initial = configuration.initial_capital
    return BacktestResults(
        engine_version=ENGINE_VERSION,
        snapshot_hash=snapshot.content_hash,
        strategy_definition_hash=hashlib.sha256(
            canonical_json(strategy.model_dump(mode="json")).encode()
        ).hexdigest(),
        price_basis=manifest.price_basis,
        price_basis_label="adjusted research simulation"
        if manifest.price_basis == PriceBasis.ADJUSTED
        else "unadjusted execution-oriented simulation",
        initial_equity=initial,
        final_equity=final_equity,
        available_cash=cash,
        absolute_return=final_equity - initial,
        percentage_return=final_equity / initial - 1,
        benchmark_final_equity=benchmark_final,
        benchmark_absolute_return=benchmark_final - initial,
        benchmark_percentage_return=benchmark_final / initial - 1,
        maximum_drawdown=min(
            (float(item["drawdown"]) for item in drawdown_curve), default=0.0
        ),
        completed_trade_count=len(trades),
        realized_pnl=sum(t.net_realized_pnl for t in trades),
        win_rate=len(gross_wins) / len(trades) if trades else None,
        average_winning_trade=sum(gross_wins) / len(gross_wins) if gross_wins else None,
        average_losing_trade=sum(gross_losses) / len(gross_losses)
        if gross_losses
        else None,
        profit_factor=sum(gross_wins) / abs(sum(gross_losses))
        if gross_losses
        else None,
        average_holding_period_bars=sum(t.holding_period_bars for t in trades)
        / len(trades)
        if trades
        else None,
        fees_paid=fees_paid,
        estimated_slippage_cost=slippage_total,
        equity_curve=equity_curve,
        drawdown_curve=drawdown_curve,
        completed_trades=trades,
        open_position=open_position,
        unfilled_final_signal=unfilled,
        warmup_evaluation_count=warmup_count,
        unevaluable_evaluation_count=unevaluable_count,
        warnings=warnings,
    )
