import React, { useState } from "react";

export default function DailyLimits({ limits, locked, onSaved }) {
  const [draft, setDraft] = useState({});
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  async function save(event) {
    event.preventDefault();
    setBusy(true);
    try {
      const response = await fetch("/api/strategy-rules", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          limits: Object.fromEntries(
            Object.entries(draft).map(([k, v]) => [k, v || null]),
          ),
        }),
      });
      if (!response.ok)
        throw new Error(
          "Could not save limits. Check the amounts and environment locks.",
        );
      onSaved((await response.json()).limits);
      setDraft({});
      setStatus("Saved. Restart the strategy monitor to apply.");
    } catch (error) {
      setStatus(error.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="records ruleSettings" onSubmit={save}>
      <div className="recordsHead">
        <div>
          <h2>Daily trading limits</h2>
          <p>
            Realized strategy P&amp;L in account currency, reset at midnight
            UTC. Leave blank to disable.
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
      <p role="status">{status}</p>
    </form>
  );
}
