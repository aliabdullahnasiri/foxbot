import React, { useEffect, useState } from "react";
import { ReportSkeleton } from "./ReportSkeleton";

const endpoint = "/api/strategy-rules";

export default function DailyLimits() {
  const [settings, setSettings] = useState(null);
  const [revision, setRevision] = useState(0);
  const [loadError, setLoadError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch(endpoint, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Could not load daily limits.");
        setSettings(await response.json());
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadError(true);
      });
    return () => controller.abort();
  }, [revision]);

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Daily trading limits</h1>
          <p>
            Pause new demo entries when realized strategy profit or loss reaches
            either limit. Open positions keep their stops and targets.
          </p>
        </div>
      </div>
      {loadError ? (
        <div className="records notice" role="alert">
          Could not load daily limits.
          <button
            className="action"
            onClick={() => {
              setLoadError(false);
              setRevision((previous) => previous + 1);
            }}
          >
            Try again
          </button>
        </div>
      ) : settings ? (
        <LimitForm
          limits={settings.limits}
          locked={settings.locked_limits}
          onSaved={setSettings}
        />
      ) : (
        <ReportSkeleton view="limits" />
      )}
    </>
  );
}

function LimitForm({ limits, locked, onSaved }) {
  const [draft, setDraft] = useState({});
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  async function save(event) {
    event.preventDefault();
    setBusy(true);
    try {
      const response = await fetch(endpoint, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          limits: Object.fromEntries(
            Object.entries(draft).map(([key, value]) => [key, value || null]),
          ),
        }),
      });
      if (!response.ok)
        throw new Error(
          "Could not save limits. Check the amounts and environment locks.",
        );
      onSaved(await response.json());
      setDraft({});
      setStatus("Saved. Restart the strategy monitor to apply.");
    } catch (error) {
      setStatus(error.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="records" onSubmit={save}>
      <div className="recordsHead">
        <div>
          <h2>Candle momentum</h2>
          <p>
            Enter positive amounts in account currency. Leave blank to disable.
            Limits reset at midnight UTC. Restart the monitor after saving.
          </p>
        </div>
      </div>
      <div className="recordsHead limitControls">
        {Object.entries({
          MAX_PROFIT: "Maximum profit",
          MAX_LOSS: "Maximum loss",
        }).map(([key, label]) => (
          <label className="limitField" key={key}>
            <span className="fieldBox">
              <span className="floatingValue">
                <span className="fieldLabel">{label}</span>
                <input
                  type="number"
                  placeholder=" "
                  step="any"
                  min="0"
                  value={draft[key] ?? limits[key] ?? ""}
                  disabled={busy || locked.includes(key)}
                  onChange={(e) => {
                    const value = e.target.value;
                    e.target.setCustomValidity(
                      value && Number(value) <= 0 ? "Enter a positive amount." : "",
                    );
                    setDraft((prev) => ({ ...prev, [key]: value }));
                    setStatus("");
                  }}
                />
              </span>
            </span>
            {locked.includes(key) && <small>Environment locked</small>}
          </label>
        ))}
        <button
          className="action"
          disabled={busy || !Object.keys(draft).length}
        >
          Save limits
        </button>
      </div>
      <p className="limitStatus" role="status">{status}</p>
    </form>
  );
}
