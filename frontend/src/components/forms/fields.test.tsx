import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { DatePickerField } from "./DatePickerField";
import { SelectField } from "./SelectField";

describe("form controls", () => {
  it("selects a calendar date without converting it through UTC", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<DatePickerField label="Start date" value="" onChange={onChange} />);
    await user.click(screen.getByRole("button", { name: "Start date" }));
    const today = new Date();
    const weekday = today.toLocaleDateString("en-US", { weekday: "long" });
    const month = today.toLocaleDateString("en-US", { month: "long" });
    const day = today.getDate();
    const dayButton = await screen.findByRole("button", {
      name: new RegExp(
        `${weekday}, ${month} ${day}(?:st|nd|rd|th)?, ${today.getFullYear()}`,
      ),
    });
    await user.click(dayButton);
    expect(onChange).toHaveBeenCalledWith(
      `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`,
    );
  });

  it("changes a Base UI select through user interaction", async () => {
    function SelectHarness() {
      const [value, setValue] = useState("adjusted");
      return (
        <>
          <SelectField
            label="Price basis"
            value={value}
            options={[
              { value: "adjusted", label: "Adjusted" },
              { value: "unadjusted", label: "Unadjusted" },
            ]}
            onValueChange={setValue}
          />
          <output>{value}</output>
        </>
      );
    }
    const user = userEvent.setup();
    render(<SelectHarness />);
    await user.click(screen.getByRole("combobox", { name: "Price basis" }));
    await user.click(await screen.findByRole("option", { name: "Unadjusted" }));
    expect(screen.getByText("unadjusted")).toBeInTheDocument();
  });
});
