import React from "react";

function Lines({ count }) {
  return Array.from({ length: count }, (_, i) => (
    <div key={i} className="skeletonRow">
      <i />
      <i />
    </div>
  ));
}

export function ReportSkeleton({ journal }) {
  const label = journal
    ? "Loading execution journal"
    : "Loading strategy research";
  return (
    <>
      <div className="loadingRail" role="progressbar" aria-label={label}>
        <span />
      </div>
      <div role="status" className="loadingAnnouncement">
        {label}…
      </div>
      <div className="reportSkeleton" aria-hidden="true">
        {!journal && (
          <>
            <div className="pageHeading">
              <div>
                <h1>Strategy analytics</h1>
                <p>
                  Compare FoxBot’s trading rules across two historical samples.
                </p>
              </div>
              <i className="skeletonAction" />
            </div>
            <i className="skeletonPeriod" />
          </>
        )}
        <div className="metrics">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="metric skeletonMetric">
              <i />
              <i />
              <i />
            </div>
          ))}
        </div>
        {!journal && (
          <div className="analysisPair">
            <div className="chartPanel skeletonChart">
              <i className="skeletonHeading" />
              <Lines count={6} />
            </div>
            <div className="studyPanel">
              <i className="skeletonHeading" />
              <Lines count={4} />
            </div>
          </div>
        )}
        <div className="records skeletonRecords">
          <i className="skeletonHeading" />
          <Lines count={5} />
        </div>
      </div>
    </>
  );
}
