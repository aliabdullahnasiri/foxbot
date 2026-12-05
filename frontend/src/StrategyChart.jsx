import { ChartPlaceholder } from "./ReportSkeleton";
import React, { lazy, Suspense } from "react";
import useMediaQuery from "@mui/material/useMediaQuery";

const BarChart = lazy(async () => {
  const { BarChart } = await import("@mui/x-charts/BarChart");
  return { default: BarChart };
});

export function StrategyChart({
  names,
  series,
  description,
  height,
  axis,
  dark = false,
  onBarClick,
}) {
  const narrow = useMediaQuery("(max-width: 620px)");
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const labelLimit = narrow ? 16 : 24;
  const tickLabelStyle = {
    fontSize: narrow ? 10 : 11,
    fill: dark ? "#d8e6e6" : "#465f65",
    fontFamily: '"Instrument Sans Variable", system-ui, sans-serif',
  };
  return (
    <div className={dark ? "strategyPlot darkStrategyPlot" : "strategyPlot"}>
      <Suspense fallback={<ChartPlaceholder height={height} dark={dark} />}>
        <BarChart
          desc={description}
          layout="horizontal"
          renderer="svg-single"
          yAxis={[
            {
              scaleType: "band",
              data: names,
              width: narrow ? 103 : 153,
              tickLabelStyle,
              valueFormatter: (name, context) =>
                context.location === "tick" && name.length > labelLimit
                  ? name.slice(0, labelLimit - 1) + "…"
                  : name,
            },
          ]}
          xAxis={[{ tickNumber: narrow ? 3 : 5, tickLabelStyle, ...axis }]}
          series={series}
          height={height}
          margin={{ left: 2, right: narrow ? 12 : 22, top: 5, bottom: 8 }}
          grid={{ vertical: true }}
          hideLegend
          borderRadius={3}
          skipAnimation={reducedMotion}
          onItemClick={onBarClick}
          sx={{
            "& .MuiChartsAxis-line, & .MuiChartsAxis-tick": {
              stroke: dark ? "#68838e" : "#b6c7c5",
            },
            "& .MuiChartsGrid-line": {
              stroke: dark ? "#3b5a66" : "#dce7e4",
            },
          }}
        />
      </Suspense>
    </div>
  );
}
