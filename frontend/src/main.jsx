import StrategyRules from "./StrategyRules";
import { StrategyChart } from "./StrategyChart";
import {
  ChartPlaceholder,
  ReportProgress,
  ReportSkeleton,
} from "./ReportSkeleton";
import { Dropdown, DataTable, RuleSearch } from "./controls";
import {
  useReactTable,
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  getPaginationRowModel,
} from "@tanstack/react-table";
import React, { lazy, Suspense, useEffect, useMemo, useState } from "react";
import {
  Button,
  Dialog,
  DialogTrigger,
  Heading,
  Label,
  ListBox,
  ListBoxItem,
  Modal,
  ModalOverlay,
  Popover,
  Select,
  SelectValue,
} from "react-aria-components";
import { createRoot } from "react-dom/client";
import {
  ArrowDownToLine,
  CalendarDays,
  ChartNoAxesColumnIncreasing,
  Check,
  ChevronDown,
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

const FillOverview = lazy(() => import("./FillOverview"));
const ResearchOutcomeCharts = lazy(() => import("./ResearchOutcomeCharts"));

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
      if (response.status === 409) throw new Error("account-mismatch");
      if (!response.ok) throw new Error("unavailable");
      return (await response.json()).data;
    });
    Promise.all([request, minimumDelay])
      .then(([data]) => {
        if (!controller.signal.aborted) setResult({ path, revision, data });
      })
      .catch((error) => {
        if (!controller.signal.aborted)
          setResult({ path, revision, error: error.message });
      });
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [path, revision]);
  const current = result.path === path && result.revision === revision;
  return [
    current
      ? result
      : {
          pending: true,
          data: result.path === path ? result.data : undefined,
        },
    () => setRevision((n) => n + 1),
  ];
}

function Notice({ result, retry, view }) {
  if (!result.error) return <ReportSkeleton view={view} />;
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

function Header({ view }) {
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
          <a
            aria-current={view === "research" ? "page" : undefined}
            href="#research"
          >
            <ChartNoAxesColumnIncreasing size={17} />
            Research
          </a>
          <a
            aria-current={view === "journal" ? "page" : undefined}
            href="#journal"
          >
            <NotebookText size={17} />
            Journal
          </a>
          <a aria-current={view === "fills" ? "page" : undefined} href="#fills">
            <Layers3 size={17} />
            Filled orders
          </a>
          <a aria-current={view === "rules" ? "page" : undefined} href="#rules">
            <SlidersHorizontal size={17} /> Rules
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
            caption="Rank by"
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
        <StrategyChart
          names={top.map((row) => ruleName(row.name))}
          description="Compare target-before-stop rates in both sample halves across the six leading rules."
          height={276}
          dark
          axis={{ min: 0, max: 60, valueFormatter: (value) => value + "%" }}
          series={[
            {
              label: "First half",
              data: top.map((row) => row.first),
              color: "#95c9d0",
              valueFormatter: rate,
            },
            {
              label: "Second half",
              data: top.map((row) => row.second),
              color: "#ffab72",
              valueFormatter: rate,
            },
          ]}
          onBarClick={(_, item) => setSelected(top[item.dataIndex].name)}
        />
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
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState(null);
  const pageSize = 10;
  const ranked = rules
    .map((rule) => ({
      ...rule,
      win: half === "second" ? (rule.wins * 100) / rule.resolved : rule.first,
    }))
    .sort((a, b) => b.win - a.win || a.name.localeCompare(b.name));

  const start = page * pageSize;
  const shown = ranked.slice(start, start + pageSize);
  const active = shown.find((row) => row.name === selected) ?? shown[0];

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
          caption="Sample half"
          value={half}
          onChange={(half) => {
            setHalf(half);
            setPage(0);
          }}
          options={[
            ["second", "Second half"],
            ["first", "First half"],
          ]}
        />
      </div>
      <div className="researchOutcomeGrid">
        <div className="researchRanked">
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
            className="outcomePlot"
            role="region"
            aria-label="Strategy outcomes ranked by win rate"
          >
            <StrategyChart
              names={shown.map((row) => ruleName(row.name))}
              description="Win and loss percentages for the published strategy simulations, ranked by win rate."
              height={Math.max(155, shown.length * 34 + 42)}
              onBarClick={(_, item) => setSelected(shown[item.dataIndex].name)}
              axis={{
                min: 0,
                max: 100,
                valueFormatter: (value) => value + "%",
              }}
              series={[
                {
                  label: "Win",
                  stack: "result",
                  data: shown.map((row) => row.win),
                  color: "#286e61",
                  valueFormatter: rate,
                },
                {
                  label: "Loss",
                  stack: "result",
                  data: shown.map((row) => 100 - row.win),
                  color: "#dfac85",
                  valueFormatter: rate,
                },
              ]}
            />
          </div>
          {ranked.length > pageSize && (
            <div
              className="pager outcomePager"
              role="group"
              aria-label="Win and loss chart pages"
            >
              <Button
                aria-label="Previous strategies"
                isDisabled={page === 0}
                onPress={() => setPage((page) => page - 1)}
              >
                <ChevronLeft size={16} />
                Previous
              </Button>
              <span aria-live="polite">
                {start + 1}–{start + shown.length} of {ranked.length}
              </span>
              <Button
                aria-label="Next strategies"
                isDisabled={start + pageSize >= ranked.length}
                onPress={() => setPage((page) => page + 1)}
              >
                Next
                <ChevronRight size={16} />
              </Button>
            </div>
          )}
        </div>
        {active && (
          <Suspense
            fallback={
              <div className="researchOutcomeDetail">
                <ChartPlaceholder height={235} />
                <ChartPlaceholder height={150} />
              </div>
            }
          >
            <ResearchOutcomeCharts
              rows={shown.map((row) => ({ ...row, name: ruleName(row.name) }))}
              active={{ ...active, name: ruleName(active.name) }}
              half={half}
              start={start}
            />
          </Suspense>
        )}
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
            <Dropdown
              label="Sort rule breakdown"
              caption="Sort by"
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

function ResearchHeading({ rules }) {
  return (
    <div className="pageHeading">
      <div>
        <h1>Strategy analytics</h1>
        <p>Compare FoxBot’s trading rules across two historical samples.</p>
      </div>
      <Button
        className="action"
        onPress={() => exportCsv(rules)}
        isDisabled={!rules}
      >
        <ArrowDownToLine size={16} />
        Export results
      </Button>
    </div>
  );
}

function Research() {
  const [result, retry] = useReport("research");
  if (!result.data)
    return (
      <>
        <ResearchHeading />
        <Notice result={result} retry={retry} view="research" />
      </>
    );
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
      <ResearchHeading rules={rules} />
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
        <Button className="action" onPress={retry} isDisabled={result.pending}>
          <RefreshCw size={16} />
          Refresh journal
        </Button>
      </div>
      {data && result.pending && <ReportProgress view="journal" />}
      {!data ? (
        <Notice result={result} retry={retry} view="journal" />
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

const fillAmount = new Intl.NumberFormat("en", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const signedFillAmount = new Intl.NumberFormat("en", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  signDisplay: "exceptZero",
});

function amountTone(display) {
  if (display.startsWith("+")) return "positive";
  if (display.startsWith("-")) return "negative";
  return "";
}

function FillProfit({ value }) {
  const display = signedFillAmount.format(value);
  return <strong className={amountTone(display)}>{display}</strong>;
}

const fillTime = (fill) => fill.time.replace("T", " ").slice(0, 19);

function FillDetails({ fill }) {
  return (
    <details className="fillDetails">
      <summary>
        Fill details
        <span className="loadingAnnouncement"> for deal {fill.ticket}</span>
      </summary>
      <dl>
        {[
          ["Order ticket", fill.order],
          ["Deal ticket", fill.ticket],
          ["Commission", fillAmount.format(fill.commission)],
          ["Swap", fillAmount.format(fill.swap)],
          ["Fee", fillAmount.format(fill.fee)],
        ].map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function FillStrategy({ value }) {
  return value ? (
    <span>{ruleName(value)}</span>
  ) : (
    <span className="unlinkedRule">Unattributed</span>
  );
}

function FillStrategyCard({ strategies, total, currency }) {
  const tracked = strategies.reduce((count, row) => count + row.fills, 0);
  const ranked = [...strategies].sort(
    (a, b) => b.orders - a.orders || a.rule.localeCompare(b.rule),
  );
  const top = ranked.slice(0, 10);
  const names = top.map((row) => ruleName(row.rule));
  const chartHeight = Math.max(145, top.length * 33 + 42);
  return (
    <section
      className="records fillStrategyCard"
      aria-labelledby="fill-strategy-title"
    >
      <div className="recordsHead">
        <div>
          <h2 id="fill-strategy-title">Strategy attribution</h2>
          <p>Top {top.length || 10} linked rules ranked by executed orders.</p>
        </div>
        <span className="strategyCoverage">
          {format(tracked)} of {format(total)} fills linked
        </span>
      </div>
      {ranked.length ? (
        <div className="strategyCharts">
          <div className="strategyChart">
            <h3>Executed orders by rule</h3>
            <div>
              <StrategyChart
                names={names}
                height={chartHeight}
                description="Number of executed broker orders attributed to each rule."
                axis={{ min: 0, tickMinStep: 1 }}
                series={[
                  {
                    label: "Executed orders",
                    data: top.map((row) => row.orders),
                    color: "#286e61",
                    valueFormatter: format,
                  },
                ]}
              />
            </div>
          </div>
          <div className="strategyChart">
            <h3>
              Net deal result by rule{currency && <small> {currency}</small>}
            </h3>
            <div>
              <StrategyChart
                names={names}
                height={chartHeight}
                description="Net deal result by rule after deal costs."
                axis={{ valueFormatter: (value) => number.format(value) }}
                series={[
                  {
                    label: "Gain",
                    stack: "net",
                    data: top.map((row) =>
                      Number(row.net) >= 0 ? Number(row.net) : null,
                    ),
                    color: "#286e61",
                    valueFormatter: (value) =>
                      value == null ? "" : signedFillAmount.format(value),
                  },
                  {
                    label: "Loss",
                    stack: "net",
                    data: top.map((row) =>
                      Number(row.net) < 0 ? Number(row.net) : null,
                    ),
                    color: "#b66546",
                    valueFormatter: (value) =>
                      value == null ? "" : signedFillAmount.format(value),
                  },
                ]}
              />
            </div>
          </div>
        </div>
      ) : (
        <div className="notice">
          No fills in this period could be linked to a strategy rule.
        </div>
      )}
    </section>
  );
}

const fillColumns = [
  {
    accessorKey: "time",
    header: "Filled (UTC)",
    cell: ({ row }) => fillTime(row.original),
  },
  { accessorKey: "side", header: "Side" },
  { accessorKey: "phase", header: "Entry / exit" },
  {
    accessorKey: "strategy",
    header: "Strategy rule",
    cell: ({ getValue }) => <FillStrategy value={getValue()} />,
  },
  {
    accessorKey: "lots",
    sortingFn: (a, b) => Number(a.original.lots) - Number(b.original.lots),
    header: "Lots",
  },
  {
    accessorKey: "price",
    sortingFn: (a, b) => Number(a.original.price) - Number(b.original.price),
    header: "Fill price",
  },
  {
    accessorKey: "profit",
    sortingFn: (a, b) => Number(a.original.profit) - Number(b.original.profit),
    header: "Profit",
    cell: ({ getValue }) => <FillProfit value={getValue()} />,
  },
  {
    id: "details",
    header: "Execution details",
    cell: ({ row }) => <FillDetails fill={row.original} />,
  },
];

function FillHistory({ table }) {
  return (
    <>
      <div className="fillTable">
        <DataTable label="Broker fill history" table={table} />
      </div>
      <ul className="fillList" aria-label="Broker fill history">
        {table.getRowModel().rows.map(({ original: fill, id }) => (
          <li key={id}>
            <div className="fillListHeading">
              <strong>
                {fill.side} / {fill.phase}
              </strong>
              <span>{fill.lots} lots</span>
            </div>
            <div className="fillListMeta">
              <time dateTime={fill.time}>{fillTime(fill)} UTC</time>
              <span>Price {fill.price}</span>
            </div>
            <div className="fillListProfit">
              <span>Strategy rule</span>
              <FillStrategy value={fill.strategy} />
            </div>
            <div className="fillListProfit">
              <span>Profit</span> <FillProfit value={fill.profit} />
            </div>
            <FillDetails fill={fill} />
          </li>
        ))}
      </ul>
    </>
  );
}

const fillDefaults = {
  query: "",
  side: "all",
  phase: "all",
  outcome: "all",
  sort: "newest",
};
const fillSorts = {
  newest: { id: "time", desc: true },
  oldest: { id: "time", desc: false },
  best: { id: "profit", desc: true },
  worst: { id: "profit", desc: false },
  volume: { id: "lots", desc: true },
  price: { id: "price", desc: true },
};

function FillFilters({
  filters,
  onChange,
  pageSize,
  setPageSize,
  count,
  total,
}) {
  const fields = [
    [
      "side",
      "Side",
      [
        ["all", "All sides"],
        ["Buy", "Buy"],
        ["Sell", "Sell"],
      ],
    ],
    [
      "phase",
      "Execution type",
      [
        ["all", "All execution types"],
        ["Entry", "Entry"],
        ["Exit", "Exit"],
        ["Reversal", "Reversal"],
        ["Close by", "Close by"],
        ["Other", "Other"],
      ],
    ],
    [
      "outcome",
      "Profit",
      [
        ["all", "All results"],
        ["positive", "Positive"],
        ["negative", "Negative"],
        ["zero", "Zero"],
      ],
    ],
    [
      "sort",
      "Sort fills",
      [
        ["newest", "Newest first"],
        ["oldest", "Oldest first"],
        ["best", "Highest profit"],
        ["worst", "Lowest profit"],
        ["volume", "Largest volume"],
        ["price", "Highest fill price"],
      ],
    ],
  ];
  const advancedCount = ["side", "phase", "outcome", "sort"].filter(
    (key) => filters[key] !== fillDefaults[key],
  ).length;
  const [draft, setDraft] = useState(fillDefaults);

  return (
    <div className="fillFilters">
      <div className="fillFilterToolbar">
        <RuleSearch
          label="Search tickets"
          placeholder="Order or deal ticket"
          clearLabel="Clear ticket search"
          value={filters.query}
          onChange={(query) => onChange({ ...filters, query })}
        />
        <DialogTrigger
          onOpenChange={(open) => {
            if (open) setDraft(filters);
          }}
        >
          <Button className="dropdownTrigger filterToggle">
            <SlidersHorizontal size={16} aria-hidden="true" />
            Advanced filters
            {advancedCount > 0 && (
              <span
                className="filterCount"
                aria-label={advancedCount + " active controls"}
              >
                {advancedCount}
              </span>
            )}
          </Button>
          <ModalOverlay className="filterOverlay" isDismissable>
            <Modal className="filterModal">
              <Dialog className="filterDialog">
                {({ close }) => (
                  <>
                    <Heading slot="title">Advanced filters</Heading>
                    <p>Filter and sort fills in the selected date range.</p>
                    <div className="filterModalFields">
                      {fields.map(([key, label, options]) => (
                        <Select
                          key={key}
                          className="floatingSelectField"
                          selectedKey={draft[key]}
                          onSelectionChange={(value) =>
                            setDraft({ ...draft, [key]: value })
                          }
                        >
                          <Label className="floatingSelectLabel">{label}</Label>
                          <Button className="dropdownTrigger floatingSelectTrigger">
                            <SelectValue />
                            <ChevronDown size={15} aria-hidden="true" />
                          </Button>
                          <Popover
                            className="dropdownMenu filterMenu"
                            offset={5}
                          >
                            <ListBox>
                              {options.map(([id, text]) => (
                                <ListBoxItem
                                  className="dropdownOption"
                                  key={id}
                                  id={id}
                                >
                                  {text}
                                </ListBoxItem>
                              ))}
                            </ListBox>
                          </Popover>
                        </Select>
                      ))}
                    </div>
                    <div className="filterModalFooter">
                      <Button
                        className="fillReset"
                        onPress={() =>
                          setDraft({ ...fillDefaults, query: filters.query })
                        }
                      >
                        Reset filters
                      </Button>
                      <div>
                        <Button className="dropdownTrigger" onPress={close}>
                          Cancel
                        </Button>
                        <Button
                          className="action"
                          onPress={() => {
                            onChange(draft);
                            close();
                          }}
                        >
                          Apply filters
                        </Button>
                      </div>
                    </div>
                  </>
                )}
              </Dialog>
            </Modal>
          </ModalOverlay>
        </DialogTrigger>
      </div>
      <div className="fillFilterSummary">
        <span role="status">
          {count === total
            ? `${format(total)} fills`
            : `${format(count)} of ${format(total)} fills`}
        </span>
        <div className="fillPageSize">
          <Dropdown
            label="Rows per page"
            value={String(pageSize)}
            options={["10", "25", "50", "100"].map((size) => [size, size])}
            onChange={(size) => setPageSize(Number(size))}
          />
        </div>
      </div>
    </div>
  );
}

function FilledOrders() {
  const [days, setDays] = useState("30");
  const [filters, setFilters] = useState(fillDefaults);
  const sorting = useMemo(() => [fillSorts[filters.sort]], [filters.sort]);
  const [result, refresh] = useReport("fills?days=" + days);
  const data = result.data;
  const netDisplay = data ? signedFillAmount.format(data.net) : "";
  const matches = useMemo(() => {
    const { query, side, phase, outcome } = filters;
    return (data?.fills ?? emptyRows).filter((fill) => {
      const ticket = query.trim();
      const sign = amountTone(signedFillAmount.format(fill.profit)) || "zero";
      return (
        (fill.ticket.includes(ticket) || fill.order.includes(ticket)) &&
        (side === "all" || side === fill.side) &&
        (phase === "all" || phase === fill.phase) &&
        (outcome === "all" || outcome === sign)
      );
    });
  }, [data, filters]);
  const table = useReactTable({
    data: matches,
    columns: fillColumns,
    state: { sorting },
    getSortedRowModel: getSortedRowModel(),
    getRowId: (row) => row.ticket,
    getCoreRowModel: getCoreRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
  });
  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Filled orders</h1>
          <p>
            Broker executions for the configured account and symbol, including
            partial fills.
          </p>
        </div>
        <div className="fillActions">
          <Dropdown
            label="Fill history period"
            caption="Date range"
            value={days}
            onChange={setDays}
            options={[
              ["7", "Last 7 days"],
              ["30", "Last 30 days"],
              ["90", "Last 90 days"],
            ]}
          />
          <Button
            className="action"
            onPress={refresh}
            isDisabled={result.pending || (!data && !result.error)}
          >
            <RefreshCw size={16} />
            Refresh fills
          </Button>
        </div>
      </div>
      {data && result.pending && <ReportProgress view="fills" />}
      {result.error ? (
        <div className="records notice" role="alert">
          {result.error === "account-mismatch"
            ? "The terminal is on a different account. Select the configured account in MT5 and retry."
            : "Could not load fill history. Check that the MT5 bridge and terminal are running, then retry."}{" "}
          <Button onPress={refresh}>Try again</Button>
        </div>
      ) : !data ? (
        <ReportSkeleton view="fills" />
      ) : data.source === "unconfigured" ? (
        <div className="records notice">
          Set MT5_LOGIN and MT5_SERVER to view fill history for the selected
          account.
        </div>
      ) : (
        <>
          <div className="metrics fillMetrics">
            <Metric
              icon={Layers3}
              label="Executed orders"
              value={format(data.orders)}
              detail="Distinct broker order tickets"
            />
            <Metric
              icon={Check}
              label="Fills"
              value={format(data.fills.length)}
              detail="Individual buy and sell deals"
            />
            <Metric
              icon={ChartNoAxesColumnIncreasing}
              label="Volume traded"
              value={fillAmount.format(data.total_lots)}
              detail="Lots across entries and exits"
            />
            <Metric
              icon={CircleDot}
              label="Net deal result"
              value={netDisplay}
              tone={amountTone(netDisplay)}
              detail={data.currency || "Account currency"}
            />
          </div>
          {data.fills.length > 0 && (
            <FillStrategyCard
              strategies={data.strategies ?? emptyRows}
              total={data.fills.length}
              currency={data.currency}
            />
          )}
          {data.fills.length > 0 && (
            <Suspense
              fallback={
                <div className="records overviewCharts">
                  <ChartPlaceholder height={300} />
                  <ChartPlaceholder height={300} />
                </div>
              }
            >
              <FillOverview fills={data.fills} currency={data.currency} />
            </Suspense>
          )}
          <section className="records">
            <div className="recordsHead">
              <div>
                <h2>Fill history</h2>
                <p>
                  {data.symbol} · {data.days} days · Monetary amounts in{" "}
                  {data.currency || "account currency"}. Net includes deal
                  profit, commission, swap and fees.
                </p>
              </div>
            </div>
            {data.fills.length > 0 && (
              <FillFilters
                filters={filters}
                onChange={setFilters}
                pageSize={table.getState().pagination.pageSize}
                setPageSize={(size) => {
                  table.setPageSize(size);
                  table.setPageIndex(0);
                }}
                count={matches.length}
                total={data.fills.length}
              />
            )}
            {matches.length ? (
              <FillHistory table={table} />
            ) : data.fills.length ? (
              <div className="notice">
                No fills match these filters.{" "}
                <Button onPress={() => setFilters(fillDefaults)}>
                  Clear filters
                </Button>
              </div>
            ) : (
              <div className="notice">
                No executions for {data.symbol} in this period.
              </div>
            )}
            {table.getPageCount() > 1 && (
              <div className="pager fillPager">
                <Button
                  isDisabled={!table.getCanPreviousPage()}
                  onPress={() => table.previousPage()}
                >
                  <ChevronLeft size={16} />
                  Previous
                </Button>
                <span>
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
  const view =
    hash === "#rules"
      ? "rules"
      : hash === "#journal"
        ? "journal"
        : hash === "#fills"
          ? "fills"
          : "research";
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
      <Header view={view} />
      <main className="shell" id="content" tabIndex={-1}>
        <div key={view} className="workspaceView">
          {view === "rules" ? (
            <StrategyRules ruleName={ruleName} />
          ) : view === "fills" ? (
            <FilledOrders />
          ) : view === "journal" ? (
            <Journal />
          ) : (
            <Research />
          )}
        </div>
      </main>
      <footer className="shell">
        FoxBot <span>/</span> Strategy analytics
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
