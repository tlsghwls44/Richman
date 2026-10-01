import type { BacktestEquityPoint, SignedExactRationalValue } from "../lib/backend";

export function ExactFraction({ value }: { value: SignedExactRationalValue }) {
  return (
    <code className="exact-rational" aria-label={`Exact fraction ${value.numerator} over ${value.denominator}`}>
      {value.numerator}/{value.denominator}
    </code>
  );
}

export function displayPercent(value: SignedExactRationalValue): string {
  const numerator = BigInt(value.numerator);
  const denominator = BigInt(value.denominator);
  const negative = numerator < BigInt(0);
  const magnitude = negative ? -numerator : numerator;
  const hundredths = (magnitude * BigInt(10_000) + denominator / BigInt(2)) / denominator;
  const whole = hundredths / BigInt(100);
  const fraction = String(hundredths % BigInt(100)).padStart(2, "0");
  return `${negative && hundredths > BigInt(0) ? "−" : ""}${whole}.${fraction}%`;
}

type ChartKind = "equity" | "drawdown";

function pointValue(point: BacktestEquityPoint, kind: ChartKind): SignedExactRationalValue {
  return kind === "equity" ? point.equity : point.drawdown;
}

function fixedCoordinate(value: SignedExactRationalValue): bigint {
  return (BigInt(value.numerator) * BigInt(1_000_000)) / BigInt(value.denominator);
}

function makeCoordinates(points: BacktestEquityPoint[], kind: ChartKind): { x: number; y: number }[] {
  const values = points.map((point) => fixedCoordinate(pointValue(point, kind)));
  let minimum = values[0] ?? BigInt(0);
  let maximum = values[0] ?? BigInt(1);
  for (const value of values) {
    if (value < minimum) minimum = value;
    if (value > maximum) maximum = value;
  }
  const range = maximum === minimum ? BigInt(1) : maximum - minimum;
  return values.map((value, index) => {
    const x = BigInt(48) + (BigInt(index) * BigInt(904)) / BigInt(Math.max(1, values.length - 1));
    const displacement = ((value - minimum) * BigInt(176)) / range;
    const y = kind === "drawdown" ? BigInt(34) + displacement : BigInt(210) - displacement;
    return { x: Number(x), y: Number(y) };
  });
}

export function BacktestChart({
  points,
  kind,
}: {
  points: BacktestEquityPoint[];
  kind: ChartKind;
}) {
  const coordinates = makeCoordinates(points, kind);

  const caption = kind === "equity" ? "Equity" : "Drawdown";
  const descriptionId = `chart-description-${kind}`;
  const firstDate = points.find((point) => point.execution_date)?.execution_date ?? "Start";
  const lastDate = [...points].reverse().find((point) => point.execution_date)?.execution_date ?? "Start";

  return (
    <figure className={`backtest-chart backtest-chart-${kind}`}>
      <figcaption>{caption}</figcaption>
      <p className="sr-only" id={descriptionId}>
        {kind === "equity"
          ? "Exact published starting equity and verified equity after each execution date."
          : "Exact persisted drawdown after each execution date; no alternate or rolling window is calculated."}
        {" "}A diamond marks the Start point, circles indicate in sample steps, and squares indicate
        out of sample steps.
        The exact fractions are available in the Exact chart data table below.
      </p>
      <svg
        viewBox="0 0 1000 250"
        role="img"
        aria-labelledby={`${descriptionId}-title`}
        aria-describedby={descriptionId}
        preserveAspectRatio="none"
      >
        <title id={`${descriptionId}-title`}>{caption}</title>
        <line x1="48" y1="210" x2="952" y2="210" className="chart-axis" />
        <line x1="48" y1="30" x2="48" y2="210" className="chart-axis" />
        {coordinates.slice(1).map((point, index) => <path key={index} d={`M${coordinates[index].x} ${coordinates[index].y} L${point.x} ${point.y}`} className="chart-line" strokeDasharray={points[index + 1].split === "OUT_OF_SAMPLE" ? "6 5" : undefined} />)}
        {coordinates.map((point, index) => {
          const data = points[index];
          if (!data) return null;
          const outOfSample = data.split === "OUT_OF_SAMPLE";
          return data.split === null ? (
            <path
              key={data.sequence_index}
              d={`M${point.x} ${point.y - 5} L${point.x + 5} ${point.y} L${point.x} ${point.y + 5} L${point.x - 5} ${point.y} Z`}
              className="chart-marker chart-marker-start"
            />
          ) : outOfSample ? (
            <rect
              key={data.sequence_index}
              x={point.x - 4}
              y={point.y - 4}
              width="8"
              height="8"
              className="chart-marker chart-marker-oos"
            />
          ) : (
            <circle
              key={data.sequence_index}
              cx={point.x}
              cy={point.y}
              r="4"
              className="chart-marker chart-marker-is"
            />
          );
        })}
      </svg>
      <div className="chart-axis-labels">{[firstDate,lastDate].map((date,index) => <time key={index} dateTime={date === "Start" ? undefined : date} aria-label={date}><span className="full-chart-date">{date}</span><span className="short-chart-date" aria-hidden="true">{date === "Start" ? date : date.slice(5)}</span></time>)}</div>
      <div className="chart-split-legend" aria-label="Split marker legend">
        <span><i className="chart-legend-diamond" aria-hidden="true" /> Start</span>
        <span><i className="chart-legend-circle" aria-hidden="true" /> IN_SAMPLE</span>
        <span><i className="chart-legend-square" aria-hidden="true" /> OUT_OF_SAMPLE</span>
      </div>
      <p className="chart-caption">{kind === "equity" ? "Verified equity at persisted execution endpoints. Starting equity = 1/1." : "Persisted verified drawdown; no recomputed window."}</p>
    </figure>
  );
}

export function BacktestGradeWarning() {
  return (
    <aside className="backtest-grade-warning" aria-labelledby="backtest-grade-warning-title">
      <p className="section-eyebrow">Result grade</p>
      <h2 id="backtest-grade-warning-title">BOUNDED_SYNTHETIC_BACKTEST</h2>
      <p>
        Research-only output from a bounded synthetic split. IN_SAMPLE and OUT_OF_SAMPLE use the
        persisted signal-date boundary; this is not independent external validation or
        walk-forward validation.
      </p>

    </aside>
  );
}

export function ExactChartDataTable({ points }: { points: BacktestEquityPoint[] }) {
  return (
    <details className="chart-data-details">
      <summary>Open exact chart data table</summary>
      <div className="research-table-wrap desktop-only">
        <table className="research-table backtest-chart-data-table">
          <caption>Every plotted point with the verified exact rational values</caption>
          <thead>
            <tr>
              <th scope="col">Index</th>
              <th scope="col">Execution date</th>
              <th scope="col">Split</th>
              <th scope="col">Equity</th>
              <th scope="col">Cumulative return</th>
              <th scope="col">Drawdown</th>
            </tr>
          </thead>
          <tbody>
            {points.map((point) => (
              <tr key={point.sequence_index}>
                <th scope="row">{point.label ?? point.sequence_index}</th>
                <td>{point.execution_date ?? "No execution date"}</td>
                <td>{point.split ?? "Start"}</td>
                <td><ExactFraction value={point.equity} /></td>
                <td>{point.cumulative_return ? <ExactFraction value={point.cumulative_return} /> : "—"}</td>
                <td><ExactFraction value={point.drawdown} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="exact-chart-cards mobile-only">{points.map((point) => <article className="card" key={point.sequence_index}><h3>{point.label ?? `${point.sequence_index} · ${point.split}`}</h3><dl className="metadata-list"><div className="metadata-row"><dt>Execution date</dt><dd>{point.execution_date ?? "No execution date"}</dd></div><div className="metadata-row"><dt>Equity</dt><dd><ExactFraction value={point.equity} /></dd></div><div className="metadata-row"><dt>Cumulative return</dt><dd>{point.cumulative_return ? <ExactFraction value={point.cumulative_return} /> : "Not applicable"}</dd></div><div className="metadata-row"><dt>Drawdown</dt><dd><ExactFraction value={point.drawdown} /></dd></div></dl></article>)}</div>
    </details>
  );
}
