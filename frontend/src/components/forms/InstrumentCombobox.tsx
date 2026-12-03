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
  value: string;
  instruments: Instrument[];
  onValueChange: (value: string) => void;
  disabled?: boolean;
  className?: string;
};

export function InstrumentCombobox({
  label,
  value,
  instruments,
  onValueChange,
  disabled = false,
  className = "",
}: InstrumentComboboxProps) {
  const id = useId();
  return (
    <div className={`grid min-w-0 gap-1.5 ${className}`}>
      <Label
        id={id}
        className="text-[11px] leading-none font-medium tracking-[0.02em] text-muted-foreground"
      >
        {label}
      </Label>
      <Combobox
        items={instruments.map((instrument) => instrument.symbol)}
        value={value}
        onValueChange={(next) => {
          if (typeof next === "string") onValueChange(next);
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
              <ComboboxItem key={instrument.symbol} value={instrument.symbol}>
                <span className="flex min-w-0 flex-col gap-0.5">
                  <strong className="font-medium">{instrument.symbol}</strong>
                  {instrument.name && (
                    <span className="truncate text-xs text-muted-foreground">
                      {instrument.name}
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
