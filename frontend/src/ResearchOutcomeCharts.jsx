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

const winColor = "#286e61";
const lossColor = "#dfac85";
const firstColor = "#a7c8c3";
const changeColor = "#a05533";
const count = new Intl.NumberFormat("en");
const percent = (value) => value.toFixed(1) + "%";
const delta = new Intl.NumberFormat("en", {
  maximumFractionDigits: 1,
  signDisplay: "exceptZero",
});

function LegendItem({ color, children }) {
  return (
    <span>
      <i aria-hidden="true" style={{ background: color }} />
      {children}
    </span>
  );
}

export default function ResearchOutcomeCharts({ rows, active, half, start }) {
  const secondHalf = half === "second";
  const sample = secondHalf ? "Second half" : "First half";
  const reduced = useMediaQuery("(prefers-reduced-motion: reduce)");
  const tickLabelStyle = { fontSize: 10, fill: "#526973" };
  const series = [
    {
      type: "bar",
      label: "First half",
      color: firstColor,
      yAxisId: "win",
      data: rows.map((row) => row.first),
      valueFormatter: percent,
    },
    {
      type: "bar",
      label: "Second half",
      color: winColor,
      yAxisId: "win",
      data: rows.map((row) => row.second),
      valueFormatter: percent,
    },
    {
      type: "line",
      label: "Change",
      color: changeColor,
      yAxisId: "change",
      data: rows.map((row) => row.second - row.first),
      showMark: true,
      curve: "linear",
      valueFormatter: (value) => `${delta.format(value)} pp`,
    },
  ];
  return (
    <aside
      className="researchOutcomeDetail"
      aria-label="Sample comparison and selected strategy"
    >
      <section className="researchOutcomeMini">
        <h3>Win rate by sample half</h3>
        <p className="overviewNote">
          The line shows the change in percentage points.
        </p>
        <div className="overviewLegend researchOutcomeLegend">
          <LegendItem color={firstColor}>First half</LegendItem>
          <LegendItem color={winColor}>Second half</LegendItem>
          <LegendItem color={changeColor}>Change</LegendItem>
        </div>
        <ChartsContainer
          height={176}
          series={series}
          desc="Win rates for both sample halves and the change for each strategy on this page."
          margin={{ left: 0, right: 0, top: 8, bottom: 4 }}
          xAxis={[
            {
              scaleType: "band",
              data: rows.map((_, i) => start + i + 1),
              tickLabelStyle,
              valueFormatter: (rank, context) =>
                context.location === "tick"
                  ? String(rank)
                  : rows[rank - start - 1].name,
            },
          ]}
          yAxis={[
            {
              id: "win",
              position: "left",
              min: 0,
              max: 60,
              width: 32,
              tickNumber: 4,
              tickLabelStyle,
              valueFormatter: (value) => value + "%",
            },
            {
              id: "change",
              position: "right",
              width: 31,
              tickNumber: 4,
              tickLabelStyle,
              valueFormatter: (value) => delta.format(value),
            },
          ]}
        >
          <ChartsGrid horizontal />
          <BarPlot borderRadius={2} skipAnimation={reduced} />
          <LinePlot skipAnimation={reduced} />
          <MarkPlot skipAnimation={reduced} />
          <ChartsXAxis />
          <ChartsYAxis axisId="win" />
          <ChartsYAxis axisId="change" />
          <ChartsTooltip trigger="axis" />
        </ChartsContainer>
        <p className="overviewNote chartRankNote">
          Ranks follow the win/loss chart.
        </p>
      </section>
      <section
        className="researchOutcomeMini selectedOutcome"
        aria-live="polite"
      >
        <div className="selectedOutcomeHeading">
          <h3>{active.name}</h3>
          <span className="selectedOutcomeSample">{sample}</span>
        </div>
        <p className="overviewNote">
          A win means the simulated trade hit its target before its stop.
          Trades that hit neither are excluded.
          {secondHalf && (
            <> {count.format(active.resolved)} trades resolved in this half.</>
          )}
        </p>
        <div className="researchDonut">
          <div className="outcomeDonut">
            <PieChart
              desc={`${active.name} win and loss rates, ${sample.toLowerCase()}`}
              height={122}
              hideLegend
              skipAnimation={reduced}
              margin={{ top: 0, right: 0, bottom: 0, left: 0 }}
              series={[
                {
                  data: [
                    { label: "Win", value: active.win, color: winColor },
                    {
                      label: "Loss",
                      value: 100 - active.win,
                      color: lossColor,
                    },
                  ],
                  innerRadius: "70%",
                  outerRadius: "92%",
                  paddingAngle: 2,
                  cornerRadius: 3,
                  valueFormatter: (item) => percent(item.value),
                },
              ]}
            />
            <div className="donutCenter">
              <strong>{percent(active.win)}</strong>
              <span>Win rate</span>
            </div>
          </div>
          <dl className="outcomeBreakdown">
            <div>
              <dt>
                <i style={{ background: winColor }} aria-hidden="true" />
                Target reached first
              </dt>
              <dd>{percent(active.win)}</dd>
            </div>
            <div>
              <dt>
                <i style={{ background: lossColor }} aria-hidden="true" />
                Stop reached first
              </dt>
              <dd>{percent(100 - active.win)}</dd>
            </div>
          </dl>
        </div>
      </section>
    </aside>
  );
}
