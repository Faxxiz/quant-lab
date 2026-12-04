import type { CoverageResponse } from "../../api/market-data";
import { Notice } from "../ui/Notice";
import { StatusBadge } from "../ui/StatusBadge";
import { assetTypeLabel, priceBasisLabel } from "../../lib/market-data-labels";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "../ui/table";

type DatasetOverviewProps = {
  coverage: CoverageResponse | null;
  loading: boolean;
  error: string;
};

function DatasetOverview({ coverage, loading, error }: DatasetOverviewProps) {
  const describeInstrument = (
    item: CoverageResponse["instruments_without_data"][number],
  ) =>
    `${item.symbol}${item.exchange ? ` · ${item.exchange}` : " · exchange unknown"} · ${item.provider_symbol}`;
  const duplicateIdentityCheck = coverage?.checks.find(
    (check) => check.code === "duplicate_identity",
  );
  const missingSessionsCheck = coverage?.checks.find(
    (check) => check.code === "missing_trading_sessions",
  );

  return (
    <section className="panel overview-panel" aria-labelledby="overview-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">LOCAL SQLITE STORE</p>
          <h2 id="overview-title">Dataset Overview</h2>
        </div>
        {coverage && (
          <span className="section-meta">
            {coverage.instrument_count} instruments ·{" "}
            {coverage.candle_count.toLocaleString()} candles
          </span>
        )}
      </div>

      {loading ? (
        <div className="loading-state" role="status">
          <span className="spinner" aria-hidden="true" />
          Loading dataset coverage…
        </div>
      ) : error ? (
        <Notice tone="error">{error}</Notice>
      ) : coverage && coverage.datasets.length === 0 ? (
        <div className="empty-state">
          <h3>No stored datasets yet</h3>
          <p>
            {coverage.instruments_without_data.length > 0
              ? `No candles are stored for ${coverage.instruments_without_data
                  .map(describeInstrument)
                  .join(", ")}. Import daily history to add coverage.`
              : "Import daily history to see locally available coverage and dataset checks."}
          </p>
        </div>
      ) : coverage ? (
        <>
          <div
            className="table-scroll"
            role="region"
            aria-label="Dataset coverage"
            tabIndex={0}
          >
            <Table
              className="candle-table coverage-table"
              containerClassName="overflow-visible"
            >
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">Instrument</TableHead>
                  <TableHead scope="col" className="text-left">
                    Interval
                  </TableHead>
                  <TableHead scope="col" className="text-left">
                    Basis
                  </TableHead>
                  <TableHead scope="col" className="text-left">
                    Stored dates
                  </TableHead>
                  <TableHead scope="col">Candles</TableHead>
                  <TableHead scope="col" className="text-left">
                    Latest import
                  </TableHead>
                  <TableHead scope="col" className="text-left">
                    Provider/source
                  </TableHead>
                  <TableHead scope="col" className="text-left">
                    Basic checks
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {coverage.datasets.map((dataset) => {
                  const issueCount = dataset.issues.reduce(
                    (total, issue) => total + issue.count,
                    0,
                  );
                  const dateRange =
                    dataset.first_date && dataset.last_date
                      ? `${dataset.first_date} – ${dataset.last_date}`
                      : "No valid date range";
                  return (
                    <TableRow
                      key={`${dataset.instrument_id}-${dataset.interval}-${dataset.price_basis}`}
                    >
                      <TableCell>
                        {dataset.symbol}
                        <small className="coverage-subline">
                          {dataset.name
                            ? `${dataset.name} · ${assetTypeLabel(dataset.asset_type)}`
                            : assetTypeLabel(dataset.asset_type)}
                        </small>
                        <small className="coverage-subline">
                          {dataset.exchange ?? "Exchange unknown"} ·{" "}
                          {dataset.provider_symbol}
                        </small>
                      </TableCell>
                      <TableCell className="text-left">
                        {dataset.interval}
                      </TableCell>
                      <TableCell className="text-left">
                        <span className="basis-tag">
                          {priceBasisLabel(dataset.price_basis)}
                        </span>
                      </TableCell>
                      <TableCell className="text-left">{dateRange}</TableCell>
                      <TableCell>
                        {dataset.candle_count.toLocaleString()}
                      </TableCell>
                      <TableCell className="text-left">
                        {dataset.latest_imported_at
                          ? new Date(
                              dataset.latest_imported_at,
                            ).toLocaleString()
                          : "No import record"}
                      </TableCell>
                      <TableCell className="text-left">
                        {dataset.provider ?? "—"}
                      </TableCell>
                      <TableCell className="text-left">
                        <StatusBadge tone={issueCount ? "bad" : "good"}>
                          {issueCount
                            ? `${issueCount} check failure${issueCount === 1 ? "" : "s"}`
                            : "No issues in basic checks"}
                        </StatusBadge>
                        {issueCount > 0 && (
                          <small className="coverage-subline">
                            {dataset.issues
                              .filter((issue) => issue.count > 0)
                              .map(
                                (issue) =>
                                  `${issue.code.replaceAll("_", " ")} (${issue.count})`,
                              )
                              .join(" · ")}
                          </small>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
          {coverage.instruments_without_data.length > 0 && (
            <p className="form-hint">
              Instruments without candles:{" "}
              {coverage.instruments_without_data
                .map(describeInstrument)
                .join(", ")}
              .
            </p>
          )}
          <div className="coverage-checks">
            <p>
              <strong>Checks performed:</strong>{" "}
              {coverage.checks
                .filter((check) => check.status === "checked")
                .map((check) => check.code.replaceAll("_", " "))
                .join(" · ")}
              .
            </p>
            <p>
              {duplicateIdentityCheck?.status ===
              "enforced_by_database_unique_indexes"
                ? "Duplicate identities are prevented by SQLite unique indexes."
                : duplicateIdentityCheck?.status}
              {missingSessionsCheck && (
                <> {missingSessionsCheck.status.replace("not_checked; ", "")}</>
              )}
            </p>
            <p>
              No detected issue does not establish completeness or strategy
              suitability.
            </p>
          </div>
        </>
      ) : null}
    </section>
  );
}

export { DatasetOverview };
