import { useId } from "react";
import { Label } from "../ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "../ui/select";

export type SelectOption = { value: string; label: string };

type SelectFieldProps = {
  label: string;
  value: string;
  options: SelectOption[];
  onValueChange: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
  className?: string;
};

export function SelectField({
  label,
  value,
  options,
  onValueChange,
  disabled = false,
  placeholder,
  className = "",
}: SelectFieldProps) {
  const id = useId();
  return (
    <div className={`grid min-w-0 gap-1.5 ${className}`}>
      <Label
        htmlFor={id}
        className="text-[11px] leading-none font-medium tracking-[0.02em] text-muted-foreground"
      >
        {label}
      </Label>
      <Select
        value={value}
        itemToStringLabel={(item) =>
          options.find((option) => option.value === item)?.label ?? String(item)
        }
        onValueChange={(next) => {
          if (next !== null) onValueChange(next);
        }}
        disabled={disabled}
      >
        <SelectTrigger id={id} className="w-full">
          <SelectValue placeholder={placeholder} />
        </SelectTrigger>
        <SelectContent align="start">
          {options.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
