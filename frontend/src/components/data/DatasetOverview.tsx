import type { CoverageResponse } from "../../api/market-data";
import { Notice } from "../ui/Notice";
import { StatusBadge } from "../ui/StatusBadge";

type DatasetOverviewProps = {
  coverage: CoverageResponse | null;
  loading: boolean;
  error: string;
};

function DatasetOverview({ coverage, loading, error }: DatasetOverviewProps) {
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
                  .map((item) => item.symbol)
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
            <table className="candle-table coverage-table">
              <thead>
                <tr>
                  <th scope="col">Instrument</th>
                  <th scope="col">Interval</th>
                  <th scope="col">Basis</th>
                  <th scope="col">Stored dates</th>
                  <th scope="col">Candles</th>
                  <th scope="col">Latest import</th>
                  <th scope="col">Provider/source</th>
                  <th scope="col">Basic checks</th>
                </tr>
              </thead>
              <tbody>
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
                    <tr
                      key={`${dataset.symbol}-${dataset.interval}-${dataset.price_basis}`}
                    >
                      <td>
                        {dataset.symbol}
                        <small className="coverage-subline">
                          {dataset.name
                            ? `${dataset.name} · ${dataset.asset_type}`
                            : dataset.asset_type}
                        </small>
                      </td>
                      <td>{dataset.interval}</td>
                      <td>
                        <span className="basis-tag">{dataset.price_basis}</span>
                      </td>
                      <td>{dateRange}</td>
                      <td>{dataset.candle_count.toLocaleString()}</td>
                      <td>
                        {dataset.latest_imported_at
                          ? new Date(
                              dataset.latest_imported_at,
                            ).toLocaleString()
                          : "No import record"}
                      </td>
                      <td>{dataset.provider ?? "—"}</td>
                      <td>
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
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {coverage.instruments_without_data.length > 0 && (
            <p className="form-hint">
              Instruments without candles:{" "}
              {coverage.instruments_without_data
                .map((item) => item.symbol)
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
