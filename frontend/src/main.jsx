import { ReportSkeleton } from "./ReportSkeleton";
import { Dropdown, DataTable, RuleSearch } from "./controls";
import {
  useReactTable,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  getPaginationRowModel,
} from "@tanstack/react-table";
import React, { useEffect, useMemo, useState } from "react";
import { Button } from "react-aria-components";
import { createRoot } from "react-dom/client";
import {
  ArrowDownToLine,
  CalendarDays,
  ChartNoAxesColumnIncreasing,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleDot,
  Clock3,
  Crosshair,
  Database,
  Layers3,
  NotebookText,
  RefreshCw,
  SlidersHorizontal,
} from "lucide-react";
import "@fontsource-variable/instrument-sans";
import "./style.css";

const number = new Intl.NumberFormat("en");
const format = (value) => number.format(value);
const rate = (value) => value.toFixed(1) + "%";
const ruleName = (key) =>
  key
    .split("-")
    .map((part, i) => {
      if (
        ["sma", "ema", "wma", "rsi", "cci", "atr", "cmo", "kd", "nr7"].includes(
          part,
        )
      )
        return part.toUpperCase();
      return i === 0 ? part[0].toUpperCase() + part.slice(1) : part;
    })
    .join(" ");

const MIN_REPORT_LOAD_MS = 650;

function useReport(path) {
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState({});
  useEffect(() => {
    const controller = new AbortController();
    let timer;
    const minimumDelay = new Promise((resolve) => {
      timer = window.setTimeout(resolve, MIN_REPORT_LOAD_MS);
    });
    const request = fetch("/api/analytics/" + path, {
      signal: controller.signal,
    }).then(async (response) => {
      if (!response.ok) throw new Error("unavailable");
      return (await response.json()).data;
    });
    Promise.all([request, minimumDelay])
      .then(([data]) => {
        if (!controller.signal.aborted) setResult({ path, revision, data });
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setResult({ path, revision, error: true });
      });
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [path, revision]);
  return [
    result.path === path && result.revision === revision ? result : {},
    () => setRevision((n) => n + 1),
  ];
}

function Notice({ result, retry, journal = false }) {
  if (!result.error) return <ReportSkeleton journal={journal} />;
  return (
    <div className="notice" role="status">
      The report could not be loaded. <Button onPress={retry}>Try again</Button>
    </div>
  );
}

function FoxMark() {
  return (
    <svg
      width="34"
      height="34"
      viewBox="0 0 40 40"
      fill="none"
      aria-hidden="true"
    >
      <rect width="40" height="40" rx="10" fill="#193c49" />
      <path d="M6 9l11 6h6l11-6-4 16-10 8L10 25z" fill="#ff985e" />
      <path d="m6 9 10 12-6 4zm28 0L24 21l6 4z" fill="#e06b38" />
      <path d="m10 25 6-4 4 6 4-6 6 4-10 8z" fill="#ffddba" />
      <path d="m17.5 27 2.5 3 2.5-3z" fill="#173541" />
    </svg>
  );
}

function Header({ journal }) {
  return (
    <header>
      <div className="shell top">
        <a href="#research" className="brand">
          <FoxMark />
          FoxBot
        </a>
        <span className="divider" />
        <span className="workspace">Analytics workspace</span>
        <nav aria-label="Workspace">
          <a aria-current={!journal ? "page" : undefined} href="#research">
            <ChartNoAxesColumnIncreasing size={17} />
            Research
          </a>
          <a aria-current={journal ? "page" : undefined} href="#journal">
            <NotebookText size={17} />
            Journal
          </a>
        </nav>
      </div>
    </header>
  );
}

function Metric({ icon: Icon, label, value, detail, tone }) {
  return (
    <div className="metric">
      <div className="metricLabel">
        <Icon size={17} />
        {label}
      </div>
      <strong className={tone || ""}>{value}</strong>
      <small>{detail}</small>
    </div>
  );
}

function exportCsv(rules) {
  const cols = ["name", "first", "second", "wins", "resolved", "unresolved"];
  const csv = [
    cols.join(","),
    ...rules.map((rule) => cols.map((col) => rule[col]).join(",")),
  ].join("\r\n");
  const url = URL.createObjectURL(
    new Blob([csv], { type: "text/csv;charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "foxbot-m1-rule-comparison.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function ResearchChart({ rules }) {
  const [half, setHalf] = useState("second");
  const [selected, setSelected] = useState(null);
  const top = [...rules].sort((a, b) => b[half] - a[half]).slice(0, 6);
  const active = top.find((r) => r.name === selected) || top[0];
  return (
    <section className="analysisPair" aria-label="Sample analysis">
      <div className="chartPanel">
        <div className="chartHead">
          <h2>Target-before-stop rate</h2>
          <Dropdown
            label="Rank rules by sample half"
            value={half}
            onChange={setHalf}
            tone="dark"
            options={[
              ["second", "Second half"],
              ["first", "First half"],
            ]}
          />
        </div>
        <div className="legend">
          <span>
            <i className="key first" />
            First half
          </span>
          <span>
            <i className="key second" />
            Second half
          </span>
        </div>
        <div className="comparison" aria-label="Six highest-ranked rules">
          <div className="comparisonAxis" aria-hidden="true">
            <span>Top six rules</span>
            <span className="axisTicks">
              {[35, 45, 55].map((n) => (
                <span key={n}>{n}%</span>
              ))}
            </span>
          </div>
          {top.map((r) => (
            <button
              key={r.name}
              className="comparisonRow"
              onClick={() => setSelected(r.name)}
              aria-pressed={r.name === active.name}
              aria-label={
                ruleName(r.name) +
                ", first half " +
                rate(r.first) +
                ", second half " +
                rate(r.second)
              }
            >
              <span>{ruleName(r.name)}</span>
              <span
                aria-hidden="true"
                className="track"
                style={{
                  "--first": (r.first - 35) * 5 + "%",
                  "--second": (r.second - 35) * 5 + "%",
                }}
              >
                <i className="join" />
                <i className="point first" />
                <i className="point second" />
              </span>
            </button>
          ))}
        </div>
        <div className="chartFoot" aria-live="polite">
          <span>
            <CircleDot size={15} />
            {ruleName(active.name)}
          </span>
          <span>
            {rate(active.first)} <span aria-hidden="true">→</span>{" "}
            {rate(active.second)}
          </span>
        </div>
      </div>
      <aside className="studyPanel">
        <div className="detailHeading">
          <Crosshair size={19} aria-hidden="true" />
          <h2>Selected rule</h2>
        </div>
        <h3>{ruleName(active.name)}</h3>
        <div className="outcomeRate">
          {rate(active.second)}
          <span>Second-half hit rate</span>
        </div>
        <div className="outcomeBar" aria-hidden="true">
          <span style={{ width: rate(active.second) }} />
        </div>
        <dl className="outcomes">
          <div>
            <dt>Target reached</dt>
            <dd>{format(active.wins)}</dd>
          </div>
          <div>
            <dt>Stop reached</dt>
            <dd>{format(active.resolved - active.wins)}</dd>
          </div>
          <div>
            <dt>Unresolved</dt>
            <dd>{format(active.unresolved)}</dd>
          </div>
        </dl>
        <details className="sampleNotes">
          <summary>Study methodology</summary>
          <dl>
            <div>
              <dt>Instrument</dt>
              <dd>Gold / US dollar</dd>
            </div>
            <div>
              <dt>Candle interval</dt>
              <dd>1 minute</dd>
            </div>
            <div>
              <dt>Sample split</dt>
              <dd>10,000 bars each</dd>
            </div>
            <div>
              <dt>Entry model</dt>
              <dd>Next bar</dd>
            </div>
          </dl>
          <p>
            Rates measure simulated target hits before a stop. Fees, slippage
            and execution latency are excluded.
          </p>
        </details>
      </aside>
    </section>
  );
}

function StrategyOutcomes({ rules, unreported }) {
  const [half, setHalf] = useState("second");
  const ranked = rules
    .map((rule) => ({
      name: rule.name,
      win: half === "second" ? (rule.wins * 100) / rule.resolved : rule.first,
    }))
    .sort((a, b) => b.win - a.win || a.name.localeCompare(b.name));

  return (
    <section className="records outcomesChart" aria-labelledby="outcomeTitle">
      <div className="recordsHead">
        <div>
          <h2 id="outcomeTitle">Strategy win and loss rates</h2>
          <p>
            {rules.length} of {rules.length + unreported.length} strategies have
            published results. Rates exclude unresolved simulations.
          </p>
        </div>
        <Dropdown
          label="Outcome chart sample half"
          value={half}
          onChange={setHalf}
          options={[
            ["second", "Second half"],
            ["first", "First half"],
          ]}
        />
      </div>
      <div className="outcomeCaption">
        <span>
          <i />
          Win · target reached
        </span>
        <span>
          <i />
          Loss · stop reached
        </span>
      </div>
      <div
        className="outcomeScroll"
        role="region"
        aria-label="Strategy outcomes ranked by win rate"
        tabIndex={0}
      >
        <table aria-label="Simulated strategy win and loss rates">
          <thead>
            <tr>
              <th scope="col">Strategy</th>
              <th scope="col">Win</th>
              <th scope="col" className="outcomeGraphic">
                <div className="outcomeScale">
                  <span>0%</span>
                  <span>50%</span>
                  <span>100%</span>
                </div>
              </th>
              <th scope="col">Loss</th>
            </tr>
          </thead>
          <tbody>
            {ranked.map(({ name, win }) => (
              <tr key={name}>
                <th scope="row">{ruleName(name)}</th>
                <td>{rate(win)}</td>
                <td className="outcomeGraphic">
                  <div aria-hidden="true" className="splitBar">
                    <i style={{ width: win + "%" }} />
                  </div>
                </td>
                <td>{rate(100 - win)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {unreported.length > 0 && (
        <details className="unreported">
          <summary>
            Strategies without published rates ({unreported.length})
          </summary>
          <ul>
            {unreported.map((name) => (
              <li key={name}>{ruleName(name)}</li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

const researchColumns = [
  {
    accessorKey: "name",
    header: "Strategy rule",
    cell: (info) => ruleName(info.getValue()),
    filterFn: (row, id, query) =>
      ruleName(row.getValue(id))
        .toLowerCase()
        .includes(query.trim().toLowerCase().replaceAll("-", " ")),
  },
  {
    accessorKey: "first",
    header: "First half",
    cell: (info) => rate(info.getValue()),
  },
  {
    accessorKey: "second",
    header: "Second half",
    cell: (info) => <b>{rate(info.getValue())}</b>,
  },
  {
    id: "change",
    header: "Change",
    accessorFn: (r) => r.second - r.first,
    cell: (info) => {
      const change = info.getValue();
      return (
        <span className={change >= 0 ? "positive" : "negative"}>
          {change >= 0 ? "+" : "−"}
          {Math.abs(change).toFixed(1)} pp
        </span>
      );
    },
  },
  {
    accessorKey: "resolved",
    header: "Wins / resolved",
    cell: (info) => (
      <>
        {format(info.row.original.wins)} / {format(info.getValue())}
      </>
    ),
  },
  { accessorKey: "unresolved", header: "Unresolved" },
];
const journalColumns = [
  {
    accessorKey: "candle_utc",
    header: "Candle (UTC)",
    cell: (info) => info.getValue().replace("T", " ").slice(0, 19),
  },
  { accessorKey: "symbol", header: "Symbol" },
  { accessorKey: "timeframe", header: "Interval" },
  { accessorKey: "strategy", header: "Strategy" },
  {
    accessorKey: "status",
    header: "Status",
    cell: (info) => (
      <span className="journalStatus" data-status={info.getValue()}>
        {info.getValue()}
      </span>
    ),
  },
];
const emptyRows = [];

function ResearchTable({ rules }) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("second");
  const viewState = useMemo(
    () => ({
      sorting: [
        { id: sort, desc: true },
        { id: "name", desc: false },
      ],
      columnFilters: query ? [{ id: "name", value: query }] : [],
    }),
    [sort, query],
  );
  const table = useReactTable({
    data: rules,
    columns: researchColumns,
    getRowId: (r) => r.name,
    state: viewState,
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
  });
  const count = table.getFilteredRowModel().rows.length;
  return (
    <section className="records">
      <div className="recordsHead">
        <div>
          <h2>Rule breakdown</h2>
          <p aria-live="polite" aria-atomic="true">
            {count} of {rules.length} rules
          </p>
        </div>
        <div className="filters">
          <RuleSearch value={query} onChange={setQuery} />
          <div className="sortField">
            <span className="fieldLabel">Sort by</span>
            <Dropdown
              label="Sort rule breakdown"
              value={sort}
              onChange={setSort}
              options={[
                ["second", "Second-half rate"],
                ["first", "First-half rate"],
                ["resolved", "Resolved trades"],
              ]}
            />
          </div>
        </div>
      </div>
      <DataTable table={table} label="Rule results" />
      {table.getPageCount() > 1 && (
        <div className="pager">
          <Button
            isDisabled={!table.getCanPreviousPage()}
            onPress={() => table.previousPage()}
          >
            <ChevronLeft size={16} />
            Previous
          </Button>
          <span aria-live="polite">
            Page {table.getState().pagination.pageIndex + 1} of{" "}
            {table.getPageCount()}
          </span>
          <Button
            isDisabled={!table.getCanNextPage()}
            onPress={() => table.nextPage()}
          >
            Next
            <ChevronRight size={16} />
          </Button>
        </div>
      )}
      {!count && (
        <div className="notice">
          No rules match “{query}”.{" "}
          <Button onPress={() => setQuery("")}>Clear search</Button>
        </div>
      )}
    </section>
  );
}

function Research() {
  const [result, retry] = useReport("research");
  if (!result.data) return <Notice result={result} retry={retry} />;
  const { rules, bars, symbol, timeframe, start, end } = result.data;
  const best = Math.max(...rules.map((r) => r.second));
  const dateLabel = new Intl.DateTimeFormat("en", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  }).formatRange(new Date(start), new Date(end));
  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Strategy analytics</h1>
          <p>Compare FoxBot’s trading rules across two historical samples.</p>
        </div>
        <Button className="action" onPress={() => exportCsv(rules)}>
          <ArrowDownToLine size={16} />
          Export results
        </Button>
      </div>
      <div className="period">
        <CalendarDays size={15} />
        {dateLabel}
        <span>
          {symbol} / {timeframe}
        </span>
      </div>
      <div className="metrics">
        <Metric
          icon={Layers3}
          label="Rules compared"
          value={rules.length}
          detail="Original strategy set"
        />
        <Metric
          icon={ChartNoAxesColumnIncreasing}
          label="Candles studied"
          value={format(bars)}
          detail="Closed one-minute bars"
        />
        <Metric
          icon={Crosshair}
          label="Highest hit rate"
          value={rate(best)}
          detail="Second-half sample"
          tone="positive"
        />
        <Metric
          icon={Check}
          label="Resolved simulations"
          value={format(rules.reduce((n, r) => n + r.resolved, 0))}
          detail="Across rules in the second half"
        />
      </div>
      <ResearchChart rules={rules} />
      <StrategyOutcomes
        rules={rules}
        unreported={result.data.unreported_rules ?? []}
      />
      <ResearchTable rules={rules} />
    </>
  );
}

function Journal() {
  const [page, setPage] = useState(0);
  const [result, retry] = useReport("journal?limit=25&offset=" + page * 25);
  const data = result.data;
  const table = useReactTable({
    data: data?.attempts ?? emptyRows,
    columns: journalColumns,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
  });

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Execution journal</h1>
          <p>
            Review recorded attempts for the configured broker account and
            symbol.
          </p>
        </div>
        <Button className="action" onPress={retry}>
          <RefreshCw size={16} />
          Refresh journal
        </Button>
      </div>
      {!data ? (
        <Notice result={result} retry={retry} journal />
      ) : (
        <>
          <div className="metrics">
            <Metric
              icon={Database}
              label="Total attempts"
              value={format(data.total)}
              detail="All recorded candles"
            />
            <Metric
              icon={Check}
              label="Filled"
              value={format(data.counts.filled || 0)}
              detail="Recorded as filled"
            />
            <Metric
              icon={Clock3}
              label="Awaiting reconciliation"
              value={format(
                (data.counts.pending || 0) + (data.counts.closing || 0),
              )}
              detail="Pending entry or close"
            />
            <Metric
              icon={SlidersHorizontal}
              label="Rejected"
              value={format(data.counts.rejected || 0)}
              detail="Recorded as rejected"
            />
          </div>
          <section className="records">
            <div className="recordsHead">
              <div>
                <h2>Recorded attempts</h2>
                <p>Most recent candle first</p>
              </div>
            </div>
            {data.attempts.length ? (
              <DataTable table={table} label="Recorded strategy attempts" />
            ) : (
              <div className="notice">
                {data.source === "unconfigured"
                  ? "Set MT5_SERVER and MT5_LOGIN in your local configuration to select an account."
                  : data.source === "missing"
                    ? "No strategy journal yet. Recorded strategy attempts will appear here."
                    : "No attempts on this page for the configured account and symbol."}
              </div>
            )}
            {(data.total > 25 || page > 0) && (
              <div className="pager">
                <Button
                  isDisabled={!page}
                  onPress={() => setPage((p) => p - 1)}
                >
                  <ChevronLeft size={16} />
                  Previous
                </Button>
                <span>Page {page + 1}</span>
                <Button
                  isDisabled={(page + 1) * 25 >= data.total}
                  onPress={() => setPage((p) => p + 1)}
                >
                  Next
                  <ChevronRight size={16} />
                </Button>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}

function App() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const update = () => {
      setHash(location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  const journal = hash === "#journal";
  return (
    <>
      <a
        className="skip"
        href="#content"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("content").focus();
        }}
      >
        Skip to content
      </a>
      <Header journal={journal} />
      <main className="shell" id="content" tabIndex={-1}>
        {journal ? <Journal /> : <Research />}
      </main>
      <footer className="shell">
        FoxBot <span>/</span> Strategy analytics
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
