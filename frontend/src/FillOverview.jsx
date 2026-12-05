import React from "react";
import useMediaQuery from "@mui/material/useMediaQuery";
import { BarPlot } from "@mui/x-charts/BarChart";
import { ChartsContainer } from "@mui/x-charts/ChartsContainer";
import { ChartsGrid } from "@mui/x-charts/ChartsGrid";
import { ChartsTooltip } from "@mui/x-charts/ChartsTooltip";
import { ChartsXAxis } from "@mui/x-charts/ChartsXAxis";
import { ChartsYAxis } from "@mui/x-charts/ChartsYAxis";
import { LinePlot, MarkPlot } from "@mui/x-charts/LineChart";
import { PieChart } from "@mui/x-charts/PieChart";

const number = new Intl.NumberFormat("en");
const money = new Intl.NumberFormat("en", {
  maximumFractionDigits: 2,
  minimumFractionDigits: 2,
});
const compact = new Intl.NumberFormat("en", {
  notation: "compact",
  maximumFractionDigits: 1,
});
const date = new Intl.DateTimeFormat("en", {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});

const buys = "#258477";
const sells = "#abcac2";
const net = "#b66546";
const closing = new Set(["Exit", "Close by", "Reversal"]);

function summarize(fills) {
  const days = new Map();
  const outcomes = [
    { id: "profit", label: "Profit", value: 0, color: buys },
    { id: "loss", label: "Loss", value: 0, color: net },
    { id: "flat", label: "Flat", value: 0, color: "#a3b6b7" },
  ];
  for (const fill of fills) {
    const key = fill.time.slice(0, 10);
    const day = days.get(key) ?? { buy: 0, sell: 0, net: 0 };
    const amount =
      Number(fill.profit) +
      Number(fill.commission) +
      Number(fill.swap) +
      Number(fill.fee);
    day[fill.side === "Buy" ? "buy" : "sell"]++;
    day.net += amount;
    days.set(key, day);
    if (closing.has(fill.phase)) {
      const rounded = Number(money.format(amount).replaceAll(",", ""));
      outcomes[rounded > 0 ? 0 : rounded < 0 ? 1 : 2].value++;
    }
  }

  const keys = [...days.keys()].sort();
  const first = new Date(keys[0]);
  const last = new Date(keys.at(-1));
  const activity = [];
  let cumulative = 0;
  for (
    const day = new Date(first);
    day <= last;
    day.setUTCDate(day.getUTCDate() + 1)
  ) {
    const key = day.toISOString().slice(0, 10);
    const row = days.get(key) ?? { buy: 0, sell: 0, net: 0 };
    cumulative += row.net;
    activity.push({ day: key, buy: row.buy, sell: row.sell, cumulative });
  }
  return { activity, outcomes };
}

function Key({ color, children }) {
  return (
    <span>
      <i aria-hidden="true" style={{ background: color }} />
      {children}
    </span>
  );
}

export default function FillOverview({ fills, currency }) {
  const reduced = useMediaQuery("(prefers-reduced-motion: reduce)");
  const narrow = useMediaQuery("(max-width: 620px)");
  const { activity, outcomes } = summarize(fills);
  const exits = outcomes.reduce((sum, outcome) => sum + outcome.value, 0);
  const positiveShare = exits
    ? Math.round((outcomes[0].value * 100) / exits)
    : 0;
  const tickLabelStyle = { fontSize: 10, fill: "#526973" };
  const barSeries = [
    {
      type: "bar",
      label: "Buy fills",
      color: buys,
      dataKey: "buy",
      stack: "fills",
      yAxisId: "count",
    },
    {
      type: "bar",
      label: "Sell fills",
      color: sells,
      dataKey: "sell",
      stack: "fills",
      yAxisId: "count",
    },
    {
      type: "line",
      label: "Cumulative net",
      color: net,
      dataKey: "cumulative",
      yAxisId: "net",
      showMark: activity.length <= 3,
      valueFormatter: (value) => (value == null ? "" : money.format(value)),
    },
  ];

  return (
    <section
      className="records fillsOverview"
      aria-labelledby="fill-overview-title"
    >
      <div className="recordsHead">
        <div>
          <h2 id="fill-overview-title">Execution overview</h2>
          <p>Broker activity and closing deal outcomes in this date range.</p>
        </div>
      </div>
      <div className="overviewCharts">
        <div className="strategyChart">
          <h3>Daily fills and cumulative net</h3>
          <div className="overviewLegend">
            <Key color={buys}>Buy fills</Key>
            <Key color={sells}>Sell fills</Key>
            <Key color={net}>
              Cumulative net{currency ? ` (${currency})` : ""}
            </Key>
          </div>
          <ChartsContainer
            desc="Daily buy and sell fill counts on the left axis and cumulative net deal result on the right axis."
            dataset={activity}
            height={260}
            series={barSeries}
            margin={{ left: 4, right: 4, top: 16, bottom: 4 }}
            xAxis={[
              {
                scaleType: "band",
                dataKey: "day",
                tickLabelStyle,
                tickLabelInterval: (_, index) =>
                  index %
                    Math.max(
                      1,
                      Math.ceil(activity.length / (narrow ? 3 : 7)),
                    ) ===
                  0,
                valueFormatter: (value) => date.format(new Date(value)),
              },
            ]}
            yAxis={[
              {
                id: "count",
                position: "left",
                min: 0,
                tickMinStep: 1,
                width: 42,
                tickLabelStyle,
                valueFormatter: (value) => compact.format(value),
              },
              {
                id: "net",
                position: "right",
                width: 49,
                tickLabelStyle,
                valueFormatter: (value) => compact.format(value),
              },
            ]}
          >
            <ChartsGrid horizontal />
            <BarPlot skipAnimation={reduced} borderRadius={2} />
            <LinePlot skipAnimation={reduced} />
            <MarkPlot skipAnimation={reduced} />
            <ChartsXAxis />
            <ChartsYAxis axisId="count" />
            <ChartsYAxis axisId="net" />
            <ChartsTooltip trigger="axis" />
          </ChartsContainer>
          <p className="overviewNote">
            Bars use the left scale. The line uses the right scale and includes
            posted deal costs.
          </p>
        </div>
        <div className="strategyChart">
          <h3>Closing deal outcomes</h3>
          {exits ? (
            <>
              <div className="outcomeDonut">
                <PieChart
                  desc="Share of closing deals with positive, negative, or zero net result."
                  height={218}
                  margin={{ top: 8, bottom: 8, left: 0, right: 0 }}
                  hideLegend
                  skipAnimation={reduced}
                  series={[
                    {
                      data: outcomes.filter((item) => item.value > 0),
                      innerRadius: "66%",
                      outerRadius: "94%",
                      paddingAngle: 2,
                      cornerRadius: 4,
                      valueFormatter: (item) =>
                        number.format(item.value) + " deals",
                    },
                  ]}
                />
                <div className="donutCenter">
                  <strong>{positiveShare}%</strong>
                  <span>Profitable</span>
                </div>
              </div>
              <div className="overviewLegend outcomeLegend">
                {outcomes.map((item) => (
                  <Key key={item.id} color={item.color}>
                    {item.label} <b>{number.format(item.value)}</b>
                  </Key>
                ))}
              </div>
              <p className="overviewNote">
                Includes exits, close-by deals, and reversals. Each deal counts
                separately.
              </p>
            </>
          ) : (
            <p className="overviewNote">No closing deals in this date range.</p>
          )}
        </div>
      </div>
    </section>
  );
}
