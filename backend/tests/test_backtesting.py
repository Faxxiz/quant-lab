from datetime import date

import pytest
from pydantic import ValidationError

from backend.data.backtesting import (
    BacktestConfiguration,
    BacktestValidationError,
    _group,
    run_backtest,
)
from backend.data.models import Candle, CandleInterval, Instrument, PriceBasis
from backend.data.research import DatasetManifest, DatasetSnapshot
from backend.data.strategies import (
    RuleCondition,
    RuleGroup,
    StrategyDefinition,
)


def make_candles(rows, *, basis=PriceBasis.UNADJUSTED):
    return [
        Candle(
            instrument_id=1,
            symbol="TEST",
            interval=CandleInterval.DAILY,
            price_basis=basis,
            session_date=date(2026, 1, i + 1),
            open=o,
            high=max(o, c) + 1,
            low=min(o, c) - 1,
            close=c,
            volume=100,
            source="synthetic",
        )
        for i, (o, c) in enumerate(rows)
    ]


def snapshot(candles, *, basis=PriceBasis.UNADJUSTED, warnings=None):
    return DatasetSnapshot(
        snapshot_id=3,
        created_at="2026-01-01T00:00:00Z",
        content_hash="a" * 64,
        candle_count=len(candles),
        warning_count=len(warnings or []),
        manifest=DatasetManifest(
            manifest_schema_version=1,
            instrument_ids=[1],
            start=date(2026, 1, 1),
            end=date(2026, 1, max(len(candles), 1)),
            interval=CandleInterval.DAILY,
            price_basis=basis,
            instruments=[
                Instrument(instrument_id=1, symbol="TEST", provider_symbol="TEST")
            ],
            candles=candles,
            imports=[],
            warnings=warnings or [],
        ),
    )


def strategy(*, entry_threshold=10, exit_threshold=10, basis=PriceBasis.UNADJUSTED):
    return StrategyDefinition(
        interval="1d",
        price_basis=basis,
        direction="long",
        entry=RuleGroup(
            logic="all",
            conditions=[
                RuleCondition(
                    value="close", operator="greater_than", threshold=entry_threshold
                )
            ],
        ),
        exit=RuleGroup(
            logic="all",
            conditions=[
                RuleCondition(
                    value="close", operator="less_than", threshold=exit_threshold
                )
            ],
        ),
    )


def config(**overrides):
    values = dict(
        initial_capital=1000,
        sizing_mode="fixed_quantity",
        sizing_value=2,
        fee_bps=0,
        slippage_bps=0,
        quantity_precision=4,
    )
    values.update(overrides)
    return BacktestConfiguration(**values)


def test_signal_fills_next_open_and_no_same_bar_round_trip():
    data = snapshot(make_candles([(9, 9), (10, 11), (12, 8), (7, 9)]))
    result = run_backtest(data, strategy(), config())
    assert len(result.completed_trades) == 1
    trade = result.completed_trades[0]
    assert (trade.entry_date, trade.entry_price) == (date(2026, 1, 3), 12)
    assert (trade.exit_date, trade.exit_price) == (date(2026, 1, 4), 7)
    assert trade.holding_period_bars == 2
    assert result.final_equity == 990
    assert result.average_losing_trade == -10
    assert result.profit_factor == 0


def test_fees_slippage_and_trade_pnl_are_accounted_once():
    data = snapshot(make_candles([(10, 9), (10, 11), (10, 11), (12, 9), (12, 12)]))
    result = run_backtest(data, strategy(), config(fee_bps=100, slippage_bps=100))
    trade = result.completed_trades[0]
    assert trade.entry_price == pytest.approx(10.1)
    assert trade.exit_price == pytest.approx(11.88)
    assert trade.entry_fee == pytest.approx(0.202)
    assert trade.exit_fee == pytest.approx(0.2376)
    assert trade.net_realized_pnl == pytest.approx(3.1204)
    assert result.fees_paid == pytest.approx(0.4396)
    assert result.estimated_slippage_cost == pytest.approx(0.44)


def test_open_position_is_marked_not_realized_and_final_signal_unfilled():
    data = snapshot(make_candles([(9, 9), (10, 11), (12, 9)]))
    result = run_backtest(data, strategy(), config())
    assert result.completed_trade_count == 0
    assert result.open_position is not None
    assert result.open_position.market_value == 18
    assert result.open_position.unrealized_pnl == -6
    assert result.unfilled_final_signal == "sell"
    assert result.win_rate is None and result.profit_factor is None


def test_all_winning_trade_metrics_have_no_losing_average_or_finite_profit_factor():
    data = snapshot(make_candles([(9, 9), (10, 11), (8, 9), (12, 12)]))
    result = run_backtest(data, strategy(), config())
    assert result.completed_trade_count == 1
    assert result.win_rate == 1
    assert result.average_winning_trade == 8
    assert result.average_losing_trade is None
    assert result.profit_factor is None
    assert result.realized_pnl == 8


def test_insufficient_cash_rounds_quantity_down_and_never_uses_leverage():
    data = snapshot(make_candles([(10, 9), (10, 11), (12, 13)]))
    result = run_backtest(
        data,
        strategy(),
        config(
            initial_capital=15,
            sizing_value=5,
            fee_bps=100,
            slippage_bps=0,
            quantity_precision=2,
        ),
    )
    assert result.open_position is not None
    assert result.open_position.quantity == 1.23
    assert result.available_cash >= 0


def test_fractional_sizing_and_metrics():
    data = snapshot(make_candles([(10, 9), (10, 11), (12, 8), (7, 9)]))
    result = run_backtest(
        data, strategy(), config(sizing_mode="equity_fraction", sizing_value=0.5)
    )
    assert result.completed_trade_count == 1
    assert result.maximum_drawdown < 0
    assert result.completed_trades[0].quantity == pytest.approx(41.6666)
    assert result.equity_curve[2]["position_market_value"] == pytest.approx(333.3328)
    assert result.equity_curve[2]["exposure_pct"] == pytest.approx(0.3999992)
    assert len(result.equity_curve) == 4
    assert len(result.drawdown_curve) == 4
    assert result.average_holding_period_bars == 2


def test_benchmark_uses_first_open_and_final_close_with_round_trip_costs():
    data = snapshot(make_candles([(9, 9), (10, 11), (12, 8)]))
    settings = config(fee_bps=100, slippage_bps=100)
    result = run_backtest(data, strategy(), settings)
    entry = 9 * 1.01
    quantity = int(1000 / (entry * 1.01) * 10_000) / 10_000
    exit_price = 8 * 0.99
    expected = 1000 - quantity * entry * 1.01 + quantity * exit_price * 0.99
    assert result.benchmark_final_equity == pytest.approx(expected)
    assert result.benchmark_percentage_return == pytest.approx(expected / 1000 - 1)


def test_adjusted_basis_is_labelled_and_mismatch_is_rejected():
    data = snapshot(
        make_candles([(10, 9), (10, 11)], basis=PriceBasis.ADJUSTED),
        basis=PriceBasis.ADJUSTED,
    )
    adjusted = strategy(basis=PriceBasis.ADJUSTED)
    result = run_backtest(data, adjusted, config())
    assert result.price_basis_label == "adjusted research simulation"
    with pytest.raises(BacktestValidationError, match="price basis"):
        run_backtest(data, strategy(), config())


def test_strategy_direction_and_empty_data_validation():
    data = snapshot(make_candles([(10, 11)]))
    with pytest.raises(BacktestValidationError, match="long-direction"):
        run_backtest(
            data, strategy().model_copy(update={"direction": "both"}), config()
        )
    empty = snapshot([])
    with pytest.raises(BacktestValidationError, match="no candles"):
        run_backtest(empty, strategy(), config())


def test_all_any_three_state_group_logic():
    true = RuleCondition(value="close", operator="greater_than", threshold=1)
    false = RuleCondition(value="close", operator="less_than", threshold=1)
    groups = [
        (RuleGroup(logic="all", conditions=[true, false]), False),
        (RuleGroup(logic="all", conditions=[true]), True),
        (RuleGroup(logic="any", conditions=[true, false]), True),
        (RuleGroup(logic="any", conditions=[false]), False),
    ]
    for group, expected in groups:
        outcome = _group(group, [[2.0] for _ in group.conditions], 0)
        assert outcome is expected
    assert _group(RuleGroup(logic="all", conditions=[true]), [[None]], 0) is None
    assert _group(RuleGroup(logic="any", conditions=[false]), [[None]], 0) is None
    assert (
        _group(RuleGroup(logic="all", conditions=[false, true]), [[2.0], [None]], 0)
        is False
    )
    assert (
        _group(RuleGroup(logic="any", conditions=[false, true]), [[2.0], [None]], 0)
        is None
    )


def test_cross_condition_warmup_and_final_unfilled_entry():
    crossing = StrategyDefinition(
        interval="1d",
        price_basis="unadjusted",
        direction="long",
        entry=RuleGroup(
            logic="all",
            conditions=[
                RuleCondition(value="close", operator="crosses_above", threshold=10)
            ],
        ),
        exit=RuleGroup(
            logic="all",
            conditions=[
                RuleCondition(value="close", operator="greater_than", threshold=100)
            ],
        ),
    )
    result = run_backtest(
        snapshot(make_candles([(9, 9), (10, 11)])), crossing, config()
    )
    assert result.unfilled_final_signal == "buy"
    assert result.unevaluable_evaluation_count >= 1
    assert result.warmup_evaluation_count >= 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"initial_capital": float("inf")},
        {"fee_bps": float("nan")},
        {"slippage_bps": 10_000},
        {"sizing_mode": "equity_fraction", "sizing_value": 1.1},
    ],
)
def test_invalid_configuration_rejected(kwargs):
    base = dict(
        initial_capital=1000,
        sizing_mode="fixed_quantity",
        sizing_value=1,
        fee_bps=0,
        slippage_bps=0,
        quantity_precision=2,
    )
    base.update(kwargs)
    with pytest.raises((ValidationError, ValueError)):
        BacktestConfiguration(**base)


def test_repeat_runs_are_identical_and_prefix_values_do_not_change():
    candles = make_candles([(9, 9), (10, 11), (12, 8), (7, 9)])
    short = run_backtest(snapshot(candles[:3]), strategy(), config())
    full = run_backtest(snapshot(candles), strategy(), config())
    repeat = run_backtest(snapshot(candles), strategy(), config())
    assert full.model_dump(mode="json") == repeat.model_dump(mode="json")
    assert short.equity_curve[:-1] == full.equity_curve[:2]


def test_missing_session_uncertainty_is_reported_without_synthetic_fill():
    candles = make_candles([(9, 9), (10, 11), (12, 8), (7, 9)])
    candles[-1] = candles[-1].model_copy(update={"session_date": date(2026, 1, 8)})
    result = run_backtest(snapshot(candles), strategy(), config())
    assert any(
        "Session completeness is unverified" in warning for warning in result.warnings
    )
    assert result.completed_trades[0].exit_date == date(2026, 1, 8)
