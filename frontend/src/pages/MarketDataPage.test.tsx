import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MarketDataPage } from "./MarketDataPage";
import { createQueryClient } from "../test/query-test-utils";

describe("Market Data", () => {
  it("explains adjusted price revisions and point-in-time limitations", () => {
    render(
      <QueryClientProvider client={createQueryClient()}>
        <MarketDataPage />
      </QueryClientProvider>,
    );

    expect(
      screen.getByText(
        /Adjusted historical prices may be revised for corporate actions that occur after a candle date\./,
      ),
    ).toHaveTextContent(
      "They are not point-in-time data and should not be treated as suitable for point-in-time backtesting.",
    );
  });
});
