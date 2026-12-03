import { useId, useState } from "react";
import { CalendarDays } from "lucide-react";
import { dateOnlyLabel, formatDateOnly, parseDateOnly } from "./date-only";
import { Button } from "../ui/ActionButton";
import { Calendar } from "../ui/calendar";
import { Label } from "../ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "../ui/popover";

type DatePickerFieldProps = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  className?: string;
  error?: string;
};

export function DatePickerField({
  label,
  value,
  onChange,
  disabled = false,
  className = "",
  error,
}: DatePickerFieldProps) {
  const labelId = useId();
  const [open, setOpen] = useState(false);
  const selected = value ? parseDateOnly(value) : undefined;

  return (
    <div className={`grid min-w-0 gap-1.5 ${className}`}>
      <Label
        id={labelId}
        className="text-[11px] leading-none font-medium tracking-[0.02em] text-muted-foreground"
      >
        {label}
      </Label>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger
          render={
            <Button
              variant="outline"
              type="button"
              className={`date-picker-trigger h-9 max-[720px]:h-[42px] w-full justify-start gap-2 rounded-md bg-input/20 px-2.5 text-left text-[13px] font-normal text-foreground hover:bg-input/40 ${error ? "border-destructive" : ""}`}
              disabled={disabled}
              aria-labelledby={labelId}
              aria-label={`${label}: ${selected ? dateOnlyLabel(value) : "choose date"}`}
              aria-invalid={Boolean(error)}
            />
          }
        >
          <CalendarDays aria-hidden="true" />
          <span>{selected ? dateOnlyLabel(value) : "Choose date"}</span>
        </PopoverTrigger>
        <PopoverContent
          className="date-picker-popover w-auto max-w-[calc(100vw-1rem)] p-2"
          align="start"
        >
          <Calendar
            mode="single"
            selected={selected}
            onSelect={(date) => {
              if (date) onChange(formatDateOnly(date));
              setOpen(false);
            }}
            autoFocus
          />
          {value && (
            <Button
              variant="quiet"
              size="sm"
              type="button"
              onClick={() => {
                onChange("");
                setOpen(false);
              }}
            >
              Clear date
            </Button>
          )}
        </PopoverContent>
      </Popover>
      {error && (
        <span className="text-xs text-destructive" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
