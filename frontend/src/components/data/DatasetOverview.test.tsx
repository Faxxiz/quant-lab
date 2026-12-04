import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DatasetOverview } from "./DatasetOverview";

const emptyCoverage = {
  instrument_count: 0,
  candle_count: 0,
  datasets: [],
  instruments_without_data: [],
  checks: [{ code: "duplicate_identity", status: "checked" }],
};

describe("Dataset Overview", () => {
  it("shows a loading state", () => {
    render(<DatasetOverview coverage={null} loading error="" />);
    expect(screen.getByText("Loading dataset coverage…")).toBeInTheDocument();
  });

  it("shows the empty database message", () => {
    render(
      <DatasetOverview coverage={emptyCoverage} loading={false} error="" />,
    );
    expect(screen.getByText("No stored datasets yet")).toBeInTheDocument();
  });

  it("shows a coverage error", () => {
    render(
      <DatasetOverview
        coverage={null}
        loading={false}
        error="Coverage unavailable"
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Coverage unavailable");
  });
});
