import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";

import { ApiError, createCampaign, resumeOperation } from "../../api/client";
import type { Operation } from "../../api/types";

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

function newKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `key-${Date.now()}`;
}

export function CreateCampaign() {
  const navigate = useNavigate();
  const [fields, setFields] = useState<Fields>(empty);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorField, setErrorField] = useState<string | null>(null);
  const [operation, setOperation] = useState<Operation | null>(null);

  function update(name: keyof Fields, value: string) {
    setFields((current) => ({ ...current, [name]: value }));
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setErrorField(null);
    const offerId = Number(fields.offerId);
    if (!fields.name.trim()) {
      setError("Campaign name is required.");
      setErrorField("name");
      return;
    }
    if (!/^[A-Za-z]{2}$/.test(fields.geo.trim())) {
      setError("GEO must be two letters, for example AU.");
      setErrorField("geo");
      return;
    }
    if (!Number.isInteger(offerId) || offerId <= 0) {
      setError("Offer id must be a positive integer.");
      setErrorField("offer");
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
    setBusy(true);
    try {
      const result = await createCampaign(
        {
          name: fields.name.trim(),
          geo: fields.geo.trim(),
          offer_id: offerId,
          ...(domainId === undefined ? {} : { domain_id: domainId }),
          ...(groupId === undefined ? {} : { group_id: groupId }),
          ...(sourceId === undefined ? {} : { traffic_source_id: sourceId }),
        },
        newKey(),
      );
      if (result.campaign && result.operation.status === "succeeded") {
        navigate(`/campaigns/${result.campaign.id}`);
        return;
      }
      setOperation(result.operation);
      setError(result.error?.message ?? "The campaign was not created.");
    } catch (reason) {
      if (reason instanceof ApiError) {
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
          <input
            id="name"
            aria-invalid={errorField === "name"}
            aria-describedby={errorField === "name" ? "create-error" : undefined}
            value={fields.name}
            onChange={(event) => update("name", event.target.value)}
            maxLength={200}
            required
          />
        </label>
        <div className="split">
          <label htmlFor="geo">
            Country GEO
            <input
              id="geo"
              aria-invalid={errorField === "geo"}
              aria-describedby={errorField === "geo" ? "create-error" : undefined}
              value={fields.geo}
              onChange={(event) => update("geo", event.target.value.toUpperCase())}
              maxLength={2}
              required
            />
          </label>
          <label htmlFor="offer">
            Offer id
            <input
              id="offer"
              aria-invalid={errorField === "offer"}
              aria-describedby={errorField === "offer" ? "create-error" : undefined}
              inputMode="numeric"
              value={fields.offerId}
              onChange={(event) => update("offerId", event.target.value)}
              required
            />
          </label>
        </div>
        <div className="split three">
          <label htmlFor="domain">
            Domain id
            <input
              id="domain"
              aria-invalid={errorField === "optional"}
              aria-describedby={errorField === "optional" ? "create-error" : undefined}
              inputMode="numeric"
              value={fields.domainId}
              onChange={(event) => update("domainId", event.target.value)}
              placeholder="First active"
            />
          </label>
          <label htmlFor="group">
            Group id
            <input
              id="group"
              aria-invalid={errorField === "optional"}
              aria-describedby={errorField === "optional" ? "create-error" : undefined}
              inputMode="numeric"
              value={fields.groupId}
              onChange={(event) => update("groupId", event.target.value)}
              placeholder="First campaigns group"
            />
          </label>
          <label htmlFor="source">
            Traffic source id
            <input
              id="source"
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
