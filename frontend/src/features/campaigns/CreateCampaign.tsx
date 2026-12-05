import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { ApiError, createCampaign, getHealth, resumeOperation } from "../../api/client";
import type { Operation } from "../../api/types";
import { clearOperationKey, operationKey } from "./operationKey";

type Fields = {
  name: string;
  geo: string;
  offerId: string;
  domainId: string;
  groupId: string;
  sourceId: string;
};

const empty: Fields = {
  name: "",
  geo: "AU",
  offerId: "101",
  domainId: "",
  groupId: "",
  sourceId: "",
};

function optionalId(value: string, label: string): number | undefined {
  const trimmed = value.trim();
  if (!trimmed) {
    return undefined;
  }
  const parsed = Number(trimmed);
  if (!Number.isInteger(parsed) || parsed <= 0) {
    throw new Error(`${label} must be a positive integer, or left blank.`);
  }
  return parsed;
}

function sentName(typed: string, prefix: string): string {
  const trimmed = typed.trim();
  const marker = prefix.trim();
  if (!marker || trimmed.startsWith(marker)) {
    return trimmed;
  }
  return `${marker}${trimmed}`;
}


export function CreateCampaign() {
  const navigate = useNavigate();
  const [fields, setFields] = useState<Fields>(empty);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorField, setErrorField] = useState<string | null>(null);
  const [prefix, setPrefix] = useState("");
  const [operation, setOperation] = useState<Operation | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    getHealth(controller.signal)
      .then((health) => setPrefix(health.campaign_name_prefix ?? ""))
      .catch(() => setPrefix(""));
    return () => controller.abort();
  }, []);

  function update(name: keyof Fields, value: string) {
    setFields((current) => ({ ...current, [name]: value }));
    const key =
      name === "offerId"
        ? "offer"
        : name === "domainId" || name === "groupId" || name === "sourceId"
          ? "optional"
          : name;
    if (errorField === key) {
      setError(null);
      setErrorField(null);
    }
  }

  function fieldMessage(field: "name" | "geo" | "offer"): string | null {
    if (field === "name" && !fields.name.trim()) {
      return "Campaign name is required.";
    }
    if (field === "geo" && !/^[A-Za-z]{2}$/.test(fields.geo.trim())) {
      return "GEO must be two letters, for example AU.";
    }
    if (field === "offer") {
      const offerId = Number(fields.offerId);
      if (!Number.isInteger(offerId) || offerId <= 0) {
        return "Offer id must be a positive integer.";
      }
    }
    return null;
  }

  function onBlur(field: "name" | "geo" | "offer") {
    const message = fieldMessage(field);
    if (message) {
      setError(message);
      setErrorField(field);
      return;
    }
    if (errorField === field) {
      setError(null);
      setErrorField(null);
    }
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setErrorField(null);
    const offerId = Number(fields.offerId);
    const nameError = fieldMessage("name");
    const geoError = fieldMessage("geo");
    const offerError = fieldMessage("offer");
    if (nameError || geoError || offerError) {
      setError(nameError ?? geoError ?? offerError);
      setErrorField(nameError ? "name" : geoError ? "geo" : "offer");
      return;
    }
    let domainId: number | undefined;
    let groupId: number | undefined;
    let sourceId: number | undefined;
    try {
      domainId = optionalId(fields.domainId, "Domain id");
      groupId = optionalId(fields.groupId, "Group id");
      sourceId = optionalId(fields.sourceId, "Traffic source id");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Check the optional ids.");
      setErrorField("optional");
      return;
    }
    const body = {
      name: fields.name.trim(),
      geo: fields.geo.trim(),
      offer_id: offerId,
      ...(domainId === undefined ? {} : { domain_id: domainId }),
      ...(groupId === undefined ? {} : { group_id: groupId }),
      ...(sourceId === undefined ? {} : { traffic_source_id: sourceId }),
    };
    setBusy(true);
    try {
      const result = await createCampaign(body, operationKey(body));
      if (result.campaign && result.operation.status === "succeeded") {
        clearOperationKey();
        navigate(`/campaigns/${result.campaign.id}`);
        return;
      }
      setOperation(result.operation);
      setError(result.error?.message ?? "The campaign was not created.");
    } catch (reason) {
      if (reason instanceof ApiError) {
        if (reason.code === "idempotency_conflict") {
          clearOperationKey();
        }
        setOperation(reason.operation);
        setError(reason.message);
      } else {
        setError("Could not create the campaign.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function onResume() {
    if (!operation) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await resumeOperation(operation.id);
      if (result.campaign && result.operation.status === "succeeded") {
        navigate(`/campaigns/${result.campaign.id}`);
        return;
      }
      setOperation(result.operation);
      setError(result.error?.message ?? "Resume did not finish the campaign.");
    } catch (reason) {
      if (reason instanceof ApiError) {
        setOperation(reason.operation ?? operation);
        setError(reason.message);
      } else {
        setError("Could not resume the operation.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h1>Create campaign</h1>
      <p className="lede">
        Two streams are created in order: a country filter that redirects to Google, then a
        fallback stream that sends the rest of the traffic to the offer.
      </p>
      {error ? (
        <p id="create-error" className="banner error" role="alert">
          {error}
        </p>
      ) : null}
      {operation ? (
        <div className="steps">
          <p>Operation {operation.status}</p>
          <ol>
            {operation.steps.map((step) => (
              <li key={step.name ?? step.status}>
                <span>{step.name}</span>
                <span className="meta">{step.status}</span>
                {step.error ? <span className="hint">{step.error}</span> : null}
              </li>
            ))}
          </ol>
          {operation.status === "failed" || operation.status === "needs_attention" ? (
            <button className="button" type="button" onClick={onResume} disabled={busy}>
              {busy ? "Resuming…" : "Resume operation"}
            </button>
          ) : null}
        </div>
      ) : null}
      <form className="form" onSubmit={onSubmit}>
        <label htmlFor="name">
          Name
          <span className="name-line">
            {prefix ? <span className="prefix-mark">{prefix}</span> : null}
            <input
              id="name"
              autoComplete="off"
              aria-invalid={errorField === "name"}
              aria-describedby={
                [prefix ? "name-prefix-hint" : "", errorField === "name" ? "create-error" : ""]
                  .filter(Boolean)
                  .join(" ") || undefined
              }
              value={fields.name}
              onChange={(event) => update("name", event.target.value)}
              onBlur={() => onBlur("name")}
              maxLength={
                prefix && !fields.name.trim().startsWith(prefix)
                  ? Math.max(1, 200 - prefix.length)
                  : 200
              }
              required
            />
          </span>
        </label>
        {prefix ? (
          <p id="name-prefix-hint" className="hint">
            {fields.name.trim()
              ? `Sent as ${sentName(fields.name, prefix)}.`
              : `A name is required. It will start with ${prefix}.`}
          </p>
        ) : null}
        <div className="split">
          <label htmlFor="geo">
            Country GEO
            <input
              id="geo"
              autoComplete="off"
              aria-invalid={errorField === "geo"}
              aria-describedby={errorField === "geo" ? "create-error geo-hint" : "geo-hint"}
              value={fields.geo}
              onChange={(event) => update("geo", event.target.value.toUpperCase())}
              onBlur={() => onBlur("geo")}
              maxLength={2}
              required
            />
            <span id="geo-hint" className="hint">
              Two letters, for example AU.
            </span>
          </label>
          <label htmlFor="offer">
            Offer id
            <input
              id="offer"
              autoComplete="off"
              aria-invalid={errorField === "offer"}
              aria-describedby={errorField === "offer" ? "create-error" : undefined}
              inputMode="numeric"
              value={fields.offerId}
              onChange={(event) => update("offerId", event.target.value)}
              onBlur={() => onBlur("offer")}
              required
            />
          </label>
        </div>
        <div className="split three">
          <label htmlFor="domain">
            Domain id <span className="opt">optional</span>
            <input
              id="domain"
              autoComplete="off"
              aria-invalid={errorField === "optional"}
              aria-describedby={errorField === "optional" ? "create-error" : undefined}
              inputMode="numeric"
              value={fields.domainId}
              onChange={(event) => update("domainId", event.target.value)}
              placeholder="First active"
            />
          </label>
          <label htmlFor="group">
            Group id <span className="opt">optional</span>
            <input
              id="group"
              autoComplete="off"
              aria-invalid={errorField === "optional"}
              aria-describedby={errorField === "optional" ? "create-error" : undefined}
              inputMode="numeric"
              value={fields.groupId}
              onChange={(event) => update("groupId", event.target.value)}
              placeholder="First campaigns group"
            />
          </label>
          <label htmlFor="source">
            Traffic source id <span className="opt">optional</span>
            <input
              id="source"
              autoComplete="off"
              aria-invalid={errorField === "optional"}
              aria-describedby={errorField === "optional" ? "create-error" : undefined}
              inputMode="numeric"
              value={fields.sourceId}
              onChange={(event) => update("sourceId", event.target.value)}
              placeholder="First active source"
            />
          </label>
        </div>
        <p className="hint">
          Blank domain, group, and source use the first valid catalogue entry. Demo ids are domain
          7, group 3, and source 4. Offer 101 exists in the demo tracker.
        </p>
        <button className="button" type="submit" disabled={busy}>
          {busy ? "Creating…" : "Create campaign"}
        </button>
      </form>
    </section>
  );
}
