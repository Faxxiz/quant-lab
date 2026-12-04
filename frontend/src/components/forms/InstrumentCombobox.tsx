import { useId } from "react";
import type { Instrument } from "../../api/market-data";
import { Label } from "../ui/label";
import {
  Combobox,
  ComboboxContent,
  ComboboxEmpty,
  ComboboxInput,
  ComboboxItem,
  ComboboxList,
} from "../ui/combobox";

type InstrumentComboboxProps = {
  label: string;
  value: number | null;
  instruments: Instrument[];
  onValueChange: (value: number | null) => void;
  disabled?: boolean;
  className?: string;
};

function instrumentOption(instrument: Instrument, duplicate = false) {
  const providerContext = instrument.provider_identifiers
    .map((item) => `${item.provider_name}: ${item.provider_symbol}`)
    .join(", ");
  const context = [instrument.exchange, providerContext]
    .filter(Boolean)
    .join(" · ");
  return `${instrument.symbol}${context ? ` · ${context}` : ""}${duplicate ? ` · listing ${instrument.instrument_id}` : ""}`;
}

export function InstrumentCombobox({
  label,
  value,
  instruments,
  onValueChange,
  disabled = false,
  className = "",
}: InstrumentComboboxProps) {
  const id = useId();
  const labels = instruments.map((instrument) => instrumentOption(instrument));
  const duplicateLabels = new Set(
    labels.filter((value, index) => labels.indexOf(value) !== index),
  );
  const optionValue = (instrument: Instrument) =>
    instrumentOption(
      instrument,
      duplicateLabels.has(instrumentOption(instrument)),
    );
  const selected = instruments.find((item) => item.instrument_id === value);
  return (
    <div className={`grid min-w-0 gap-1.5 ${className}`}>
      <Label
        id={id}
        className="text-[11px] leading-none font-medium tracking-[0.02em] text-muted-foreground"
      >
        {label}
      </Label>
      <Combobox
        items={instruments.map(optionValue)}
        value={selected ? optionValue(selected) : ""}
        onValueChange={(next) => {
          if (typeof next !== "string") return;
          const item = instruments.find(
            (candidate) => optionValue(candidate) === next,
          );
          onValueChange(item?.instrument_id ?? null);
        }}
        disabled={disabled}
      >
        <ComboboxInput
          aria-labelledby={id}
          placeholder={
            instruments.length ? "Search instruments" : "No instruments"
          }
          showClear
          className="w-full"
        />
        <ComboboxContent>
          <ComboboxList>
            {instruments.map((instrument) => (
              <ComboboxItem
                key={instrument.instrument_id}
                value={optionValue(instrument)}
              >
                <span className="flex min-w-0 flex-col gap-0.5">
                  <strong className="font-medium">{instrument.symbol}</strong>
                  {(instrument.name ||
                    instrument.exchange ||
                    instrument.provider_identifiers.length > 0) && (
                    <span className="truncate text-xs text-muted-foreground">
                      {[
                        instrument.name,
                        instrument.exchange,
                        ...instrument.provider_identifiers.map(
                          (item) =>
                            `${item.provider_name}: ${item.provider_symbol}`,
                        ),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  )}
                </span>
              </ComboboxItem>
            ))}
          </ComboboxList>
          <ComboboxEmpty>No matching instruments.</ComboboxEmpty>
        </ComboboxContent>
      </Combobox>
    </div>
  );
}
