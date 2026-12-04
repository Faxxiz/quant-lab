import { useMemo, useState } from "react";
import {
  useArchiveStrategyMutation,
  useCreateStrategyMutation,
  useStrategiesQuery,
  useUpdateStrategyMutation,
} from "../api/queries";
import type {
  RuleCondition,
  RuleGroup,
  Strategy,
  StrategyDefinition,
  StrategyOperator,
  StrategyPayload,
  StrategyValue,
} from "../api/strategies";
import { Button } from "../components/ui/ActionButton";
import { Notice } from "../components/ui/Notice";
import { SelectField } from "../components/forms/SelectField";
import { Input } from "../components/ui/input";

const valueOptions = [
  { value: "close", label: "Close" },
  { value: "sma", label: "SMA" },
  { value: "ema", label: "EMA" },
  { value: "rsi", label: "RSI" },
  { value: "macd", label: "MACD" },
  { value: "macd_signal", label: "MACD Signal" },
  { value: "macd_histogram", label: "MACD Histogram" },
];
const operatorOptions = [
  { value: "greater_than", label: "Greater than" },
  { value: "less_than", label: "Less than" },
  { value: "greater_than_or_equal", label: "At least" },
  { value: "less_than_or_equal", label: "At most" },
  { value: "crosses_above", label: "Crosses above" },
  { value: "crosses_below", label: "Crosses below" },
];
const emptyGroup = (): RuleGroup => ({
  logic: "all",
  conditions: [
    { value: "close", operator: "greater_than", threshold: 0, parameters: {} },
  ],
});
const freshDefinition = (): StrategyDefinition => ({
  definition_schema_version: 1,
  interval: "1d",
  price_basis: "adjusted",
  direction: "long",
  entry: emptyGroup(),
  exit: emptyGroup(),
});
const paramPeriod = (value: StrategyValue): Record<string, number> =>
  value === "sma" || value === "ema" || value === "rsi"
    ? { period: 20 }
    : value.startsWith("macd")
      ? { fast_period: 12, slow_period: 26, signal_period: 9 }
      : {};

function RuleEditor({
  title,
  group,
  onChange,
}: {
  title: string;
  group: RuleGroup;
  onChange: (group: RuleGroup) => void;
}) {
  const setCondition = (index: number, patch: Partial<RuleCondition>) =>
    onChange({
      ...group,
      conditions: group.conditions.map((condition, i) =>
        i === index ? { ...condition, ...patch } : condition,
      ),
    });
  return (
    <section className="strategy-rule-section">
      <div className="strategy-rule-heading">
        <h3>{title}</h3>
        <SelectField
          label={`${title} logic`}
          value={group.logic}
          options={[
            { value: "all", label: "ALL conditions" },
            { value: "any", label: "ANY condition" },
          ]}
          onValueChange={(logic) =>
            onChange({ ...group, logic: logic as RuleGroup["logic"] })
          }
        />
      </div>
      {group.conditions.map((condition, index) => (
        <div className="strategy-condition" key={`${title}-${index}`}>
          <SelectField
            label="Value"
            value={condition.value}
            options={valueOptions}
            onValueChange={(value) =>
              setCondition(index, {
                value: value as StrategyValue,
                parameters: paramPeriod(value as StrategyValue),
              })
            }
          />
          {Object.entries(condition.parameters).map(([key, value]) => (
            <label className="strategy-field" key={key}>
              {key.replaceAll("_", " ")}
              <Input
                type="number"
                min={1}
                max={500}
                value={value}
                onChange={(event) =>
                  setCondition(index, {
                    parameters: {
                      ...condition.parameters,
                      [key]: Number(event.target.value),
                    },
                  })
                }
              />
            </label>
          ))}
          <SelectField
            label="Operator"
            value={condition.operator}
            options={operatorOptions}
            onValueChange={(operator) =>
              setCondition(index, { operator: operator as StrategyOperator })
            }
          />
          <label className="strategy-field">
            Threshold
            <Input
              type="number"
              step="any"
              value={condition.threshold}
              onChange={(event) =>
                setCondition(index, { threshold: Number(event.target.value) })
              }
            />
          </label>
          <Button
            variant="quiet"
            size="sm"
            type="button"
            disabled={group.conditions.length === 1}
            onClick={() =>
              onChange({
                ...group,
                conditions: group.conditions.filter((_, i) => i !== index),
              })
            }
          >
            Remove
          </Button>
        </div>
      ))}
      <Button
        variant="secondary"
        size="sm"
        type="button"
        onClick={() =>
          onChange({
            ...group,
            conditions: [
              ...group.conditions,
              {
                value: "close",
                operator: "greater_than",
                threshold: 0,
                parameters: {},
              },
            ],
          })
        }
      >
        Add condition
      </Button>
    </section>
  );
}

export function StrategyLabPage() {
  const query = useStrategiesQuery();
  const create = useCreateStrategyMutation();
  const update = useUpdateStrategyMutation();
  const archive = useArchiveStrategyMutation();
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [definition, setDefinition] = useState(freshDefinition);
  const [expectedRevision, setExpectedRevision] = useState<number | null>(null);
  const [formError, setFormError] = useState("");
  const selected = useMemo(
    () => query.data?.find((item) => item.strategy_id === selectedId) ?? null,
    [query.data, selectedId],
  );
  const busy = create.isPending || update.isPending || archive.isPending;
  const open = (strategy: Strategy) => {
    setSelectedId(strategy.strategy_id);
    setName(strategy.name);
    setDescription(strategy.description ?? "");
    setDefinition(strategy.definition);
    setExpectedRevision(strategy.current_revision);
    setFormError("");
  };
  const reset = () => {
    setSelectedId(null);
    setExpectedRevision(null);
    setName("");
    setDescription("");
    setDefinition(freshDefinition());
    setFormError("");
  };
  const submit = async () => {
    setFormError("");
    if (!name.trim()) {
      setFormError("Enter a strategy name.");
      return;
    }
    const payload: StrategyPayload = {
      name: name.trim(),
      description: description.trim() || null,
      definition,
    };
    try {
      const saved =
        selectedId === null
          ? await create.mutateAsync(payload)
          : await update.mutateAsync({
              id: selectedId,
              revision: expectedRevision ?? 1,
              payload,
            });
      open(saved);
    } catch (error) {
      setFormError(
        error instanceof Error ? error.message : "Could not save strategy.",
      );
    }
  };
  const archiveSelected = async () => {
    if (!selectedId) return;
    try {
      const result = await archive.mutateAsync(selectedId);
      open(result);
    } catch (error) {
      setFormError(
        error instanceof Error ? error.message : "Could not archive strategy.",
      );
    }
  };
  if (query.isLoading)
    return (
      <div className="loading-state" role="status">
        Loading strategies…
      </div>
    );
  return (
    <div className="strategy-workspace">
      <header className="page-heading">
        <div>
          <p className="eyebrow">Research workspace</p>
          <h1>Strategy Lab</h1>
          <p className="upcoming-copy">
            Create and version deterministic strategy definitions. This
            workspace does not evaluate or execute strategies.
          </p>
        </div>
        <Button onClick={reset}>New strategy</Button>
      </header>
      {query.isError && <Notice tone="error">{query.error.message}</Notice>}
      <div className="strategy-layout">
        <aside className="strategy-list" aria-label="Strategies">
          <h2>Saved strategies</h2>
          {query.data?.length ? (
            query.data.map((strategy) => (
              <button
                type="button"
                className={`strategy-list-item ${strategy.strategy_id === selectedId ? "active" : ""}`}
                key={strategy.strategy_id}
                onClick={() => open(strategy)}
              >
                <strong>{strategy.name}</strong>
                <span>
                  {strategy.definition.direction} ·{" "}
                  {strategy.definition.interval} ·{" "}
                  {strategy.definition.price_basis}
                </span>
                <small>
                  {strategy.status} · revised {strategy.current_revision}
                </small>
              </button>
            ))
          ) : (
            <p className="muted-copy">
              No strategies yet. Create one to begin.
            </p>
          )}
        </aside>
        <main className="strategy-editor" aria-label="Strategy editor">
          <div className="strategy-editor-heading">
            <h2>{selected ? `Edit ${selected.name}` : "New strategy"}</h2>
            {selected && (
              <span className="badge badge-muted">
                Revision {selected.current_revision}
              </span>
            )}
          </div>
          {selected?.status === "archived" && (
            <Notice tone="info">
              Archived strategy. Its saved revisions remain available.
            </Notice>
          )}
          <div className="strategy-meta-grid">
            <label className="strategy-field">
              Name
              <Input
                value={name}
                maxLength={120}
                onChange={(event) => setName(event.target.value)}
              />
            </label>
            <label className="strategy-field">
              Description
              <Input
                value={description}
                maxLength={2000}
                onChange={(event) => setDescription(event.target.value)}
              />
            </label>
          </div>
          <div className="strategy-config-grid">
            <SelectField
              label="Direction"
              value={definition.direction}
              options={[
                { value: "long", label: "Long" },
                { value: "short", label: "Short" },
                { value: "both", label: "Both" },
              ]}
              onValueChange={(direction) =>
                setDefinition({
                  ...definition,
                  direction: direction as StrategyDefinition["direction"],
                })
              }
            />
            <SelectField
              label="Interval"
              value={definition.interval}
              options={[
                { value: "1d", label: "Daily" },
                { value: "1m", label: "1 minute" },
                { value: "5m", label: "5 minutes" },
                { value: "15m", label: "15 minutes" },
                { value: "30m", label: "30 minutes" },
                { value: "1h", label: "1 hour" },
              ]}
              onValueChange={(interval) =>
                setDefinition({
                  ...definition,
                  interval: interval as StrategyDefinition["interval"],
                })
              }
            />
            <SelectField
              label="Price basis"
              value={definition.price_basis}
              options={[
                { value: "adjusted", label: "Adjusted" },
                { value: "unadjusted", label: "Unadjusted" },
              ]}
              onValueChange={(price_basis) =>
                setDefinition({
                  ...definition,
                  price_basis: price_basis as StrategyDefinition["price_basis"],
                })
              }
            />
          </div>
          <p className="strategy-semantics">
            Crosses above: previous value ≤ threshold and current value &gt;
            threshold. Crosses below uses previous ≥ threshold and current &lt;
            threshold. Conditions with unavailable current or previous values
            are unevaluable; warm-up is never treated as a signal.
          </p>
          <RuleEditor
            title="Entry rules"
            group={definition.entry}
            onChange={(entry) => setDefinition({ ...definition, entry })}
          />
          <RuleEditor
            title="Exit rules"
            group={definition.exit}
            onChange={(exit) => setDefinition({ ...definition, exit })}
          />
          {formError && (
            <Notice tone="error">
              {formError.includes("409") ||
              formError.includes("current_revision")
                ? `Revision conflict: ${formError}. Reload the current strategy before saving again.`
                : formError}
            </Notice>
          )}
          {(create.isSuccess || update.isSuccess) && !formError && (
            <Notice tone="success">
              Strategy saved as revision{" "}
              {selected?.current_revision ?? expectedRevision}.
            </Notice>
          )}
          <div className="strategy-actions">
            <Button
              disabled={busy || selected?.status === "archived"}
              onClick={submit}
            >
              {busy
                ? "Saving…"
                : selected
                  ? "Save revision"
                  : "Create strategy"}
            </Button>
            {selected?.status === "active" && (
              <Button
                variant="secondary"
                disabled={busy}
                onClick={archiveSelected}
              >
                Archive
              </Button>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
