import React, { useEffect, useState } from "react";
import { Button, Switch } from "react-aria-components";
import { Check, LockKeyhole, Save } from "lucide-react";
import { Dropdown, RuleSearch } from "./controls";
import { ReportSkeleton } from "./ReportSkeleton";

import DailyLimits from "./DailyLimits";

const endpoint = "/api/strategy-rules";

export default function StrategyRules({ ruleName }) {
  const [limits, setLimits] = useState({});
  const [lockedLimits, setLockedLimits] = useState([]);
  const [rules, setRules] = useState(null);
  const [revision, setRevision] = useState(0);
  const [changes, setChanges] = useState({});
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [loadError, setLoadError] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch(endpoint, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error("Could not load strategy rules.");
        const { data, limits, locked_limits } = await response.json();
        setLimits(limits);
        setLockedLimits(locked_limits);
        setRules(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setLoadError(true);
      });
    return () => controller.abort();
  }, [revision]);

  const changeCount = Object.keys(changes).length;
  const enabled = rules?.filter(
    (rule) => changes[rule.name] ?? rule.enabled,
  ).length;
  const visible = rules?.filter((rule) => {
    const normalized = query.trim().toLowerCase().replaceAll("-", " ");
    const active = changes[rule.name] ?? rule.enabled;
    return (
      ruleName(rule.name).toLowerCase().includes(normalized) &&
      (filter === "all" || active === (filter === "enabled"))
    );
  });

  function toggle(rule, next) {
    setNotice(null);
    setChanges((previous) => {
      const draft = { ...previous };
      if (next === rule.enabled) delete draft[rule.name];
      else draft[rule.name] = next;
      return draft;
    });
  }

  async function save() {
    setSaving(true);
    setNotice(null);
    try {
      const response = await fetch(endpoint, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ changes }),
      });
      if (!response.ok) {
        const { detail } = await response.json().catch(() => ({}));
        throw new Error(
          typeof detail === "string"
            ? detail
            : "Could not save rule preferences.",
        );
      }
      const { data } = await response.json();
      setRules(data);
      setChanges({});
      setNotice({
        text: "Saved. Restart the strategy monitor to apply these changes.",
      });
    } catch (error) {
      setNotice({ text: error.message, error: true });
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="pageHeading">
        <div>
          <h1>Strategy rules</h1>
          <p>
            Choose which rules participate in strategy voting the next time the
            monitor starts.
          </p>
        </div>
        <Button
          className="action"
          onPress={save}
          isDisabled={!changeCount || saving}
        >
          <Save size={16} aria-hidden="true" />
          {saving ? "Saving…" : "Save changes"}
        </Button>
      </div>
      {loadError ? (
        <div className="records notice" role="alert">
          Could not load strategy rules. Check the local dashboard
          configuration.
          <Button
            onPress={() => {
              setLoadError(false);
              setRevision((previous) => previous + 1);
            }}
          >
            Try again
          </Button>
        </div>
      ) : !rules ? (
        <ReportSkeleton view="rules" />
      ) : (
        <>
          <div className="ruleSaveStatus" aria-live="polite">
            {notice ? (
              <p className={notice.error ? "negative" : "positive"}>
                {!notice.error && <Check size={16} aria-hidden="true" />}
                {notice.text}
              </p>
            ) : (
              <p>
                {changeCount
                  ? `${changeCount} unsaved ${changeCount === 1 ? "change" : "changes"}`
                  : "Changes apply after restarting the strategy monitor."}
              </p>
            )}
            {changeCount > 0 && (
              <Button
                className="fillReset"
                onPress={() => {
                  setChanges({});
                  setNotice(null);
                }}
                isDisabled={saving}
              >
                Discard changes
              </Button>
            )}
          </div>
          <DailyLimits
            limits={limits}
            locked={lockedLimits}
            onSaved={setLimits}
          />
          <section
            className="records ruleSettings"
            aria-labelledby="rule-settings-title"
          >
            <div className="recordsHead">
              <div>
                <h2 id="rule-settings-title">Rule switches</h2>
                <p>
                  {enabled} enabled / {rules.length} total
                </p>
              </div>
              <div className="ruleSettingsToolbar">
                <RuleSearch value={query} onChange={setQuery} />
                <Dropdown
                  label="Rule status filter"
                  caption="Status"
                  value={filter}
                  onChange={setFilter}
                  options={[
                    ["all", "All rules"],
                    ["enabled", "Enabled"],
                    ["disabled", "Disabled"],
                  ]}
                />
              </div>
            </div>
            {visible.length ? (
              <ul className="ruleSettingsList">
                {visible.map((rule) => (
                  <li key={rule.name}>
                    <div>
                      <strong>{ruleName(rule.name)}</strong>
                      {rule.locked && (
                        <span className="ruleEnvironment">
                          <LockKeyhole size={13} aria-hidden="true" />
                          Controlled by environment
                        </span>
                      )}
                    </div>
                    <Switch
                      className="ruleSwitch"
                      aria-label={ruleName(rule.name)}
                      isSelected={changes[rule.name] ?? rule.enabled}
                      isDisabled={rule.locked || saving}
                      onChange={(next) => toggle(rule, next)}
                    >
                      <span className="ruleSwitchTrack" aria-hidden="true" />
                      <span aria-hidden="true">
                        {(changes[rule.name] ?? rule.enabled)
                          ? "Enabled"
                          : "Disabled"}
                      </span>
                    </Switch>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="notice">
                No rules match these filters.{" "}
                <Button
                  onPress={() => {
                    setQuery("");
                    setFilter("all");
                  }}
                >
                  Clear filters
                </Button>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
