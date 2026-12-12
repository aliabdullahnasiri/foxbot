import React from "react";
import { createPortal } from "react-dom";

const reportLabels = {
  research: "Loading strategy research",
  journal: "Loading execution journal",
  fills: "Loading filled orders",
  limits: "Loading daily limits",
};

export function ReportProgress({ view }) {
  const label = reportLabels[view];
  return createPortal(
    <>
      <div className="loadingRail" role="progressbar" aria-label={label}>
        <span />
      </div>
      <span className="loadingAnnouncement" role="status">
        {label}…
      </span>
    </>,
    document.body,
  );
}

function SkeletonRows({ widths, table = false }) {
  return widths.map((width, index) => (
    <div className={table ? "skeletonTableRow" : "skeletonPlotRow"} key={index}>
      <span className="skeletonBlock skeletonLine" />
      <span
        className="skeletonBlock skeletonBar"
        style={{ width: width + "%" }}
      />
      {table && <span className="skeletonBlock skeletonNumber" />}
    </div>
  ));
}

function SkeletonPanel({ children, className }) {
  return (
    <div className={className}>
      <div className="skeletonPanelHead">
        <span className="skeletonBlock skeletonHeading" />
        <span className="skeletonBlock skeletonCaption" />
      </div>
      {children}
    </div>
  );
}

export function ChartPlaceholder({ height, dark }) {
  return (
    <div
      className={`chartPlaceholder skeletonSurface${dark ? " skeletonDark" : ""}`}
      role="status"
      aria-label="Loading chart"
      style={{ height }}
    >
      <div className="skeletonChartRows" aria-hidden="true">
        <SkeletonRows widths={[80, 72, 64, 58, 53]} />
      </div>
    </div>
  );
}

export function ReportSkeleton({ view }) {
  return (
    <>
      <ReportProgress view={view} />
      <div className="reportSkeleton skeletonSurface" aria-hidden="true">
        {view === "research" && (
          <span className="skeletonBlock skeletonPeriod" />
        )}
        {view !== "limits" && (
          <div className={`metrics${view === "fills" ? " fillMetrics" : ""}`}>
            {[0, 1, 2, 3].map((index) => (
              <div key={index} className="metric skeletonMetric">
                <span className="skeletonBlock skeletonLine" />
                <span className="skeletonBlock skeletonValue" />
                <span className="skeletonBlock skeletonCaption" />
              </div>
            ))}
          </div>
        )}
        {view === "research" && (
          <div className="analysisPair">
            <SkeletonPanel className="chartPanel skeletonDark">
              <div className="skeletonChartRows">
                <SkeletonRows widths={[84, 72, 75, 68, 64, 59]} />
              </div>
            </SkeletonPanel>
            <SkeletonPanel className="studyPanel">
              <span className="skeletonBlock skeletonValue" />
              <SkeletonRows widths={[68, 58, 38]} />
            </SkeletonPanel>
          </div>
        )}
        {view === "fills" && (
          <SkeletonPanel className="records skeletonAttribution">
            <div className="strategyCharts">
              {[0, 1].map((index) => (
                <div key={index} className="strategyChart">
                  <span className="skeletonBlock skeletonLine" />
                  <SkeletonRows widths={[78, 63, 55, 46]} />
                </div>
              ))}
            </div>
          </SkeletonPanel>
        )}
        <SkeletonPanel className="records skeletonRecords">
          <div className="skeletonTableHead">
            <span className="skeletonBlock skeletonLine" />
            <span className="skeletonBlock skeletonLine" />
            <span className="skeletonBlock skeletonLine" />
          </div>
          {view !== "limits" && <SkeletonRows table widths={[64, 81, 49, 73, 56]} />}
        </SkeletonPanel>
      </div>
    </>
  );
}
