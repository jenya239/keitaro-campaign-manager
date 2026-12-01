import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import {
  ApiError,
  addOffer,
  armDemoFault,
  bringBack,
  cancelStream,
  divergeDemoStream,
  fetchCampaign,
  getCampaign,
  getHealth,
  pinLink,
  pushStream,
  removeLink,
  searchOffers,
  unpinLink,
} from "../../api/client";
import type { Campaign, Health, OfferLink, Stream } from "../../api/types";
import { activeShareTotal, displayOrder } from "./order";

type Notice = {
  tone: "error" | "conflict" | "sync" | "unavailable";
  title: string;
  message: string;
  detail?: string;
};

function describe(value: unknown): string {
  if (!Array.isArray(value)) {
    return "";
  }
  return value
    .map((item) => {
      if (!item || typeof item !== "object") {
        return "";
      }
      const row = item as Record<string, unknown>;
      const id = row.offer_id;
      const share = row.share;
      const state = row.status ?? row.state ?? "";
      return `${String(id)} ${String(share)}% ${String(state)}`.trim();
    })
    .filter(Boolean)
    .join(" · ");
}

function noticeFor(error: ApiError): Notice {
  if (
    error.status === 0 ||
    error.code === "keitaro_unavailable" ||
    error.code === "keitaro_not_configured"
  ) {
    return {
      tone: "unavailable",
      title: "Keitaro is unavailable",
      message: error.message,
    };
  }
  if (error.code === "remote_conflict") {
    const base = describe(error.details.base);
    const remote = describe(error.details.remote);
    const local = describe(error.details.local);
    return {
      tone: "conflict",
      title: "Keitaro changed this stream",
      message:
        "Push was not sent. Cancel discards your draft and keeps the last confirmed snapshot. Fetch is available after the draft is gone.",
      detail: `Last confirmed: ${base || "—"}. Tracker now: ${remote || "—"}. Your draft: ${local || "—"}.`,
    };
  }
  if (error.status >= 500 || error.code === "keitaro_rejected" || error.code === "verify_failed") {
    return {
      tone: "sync",
      title: "The tracker did not accept the change",
      message: `${error.message} Local edits are still unpublished.`,
    };
  }
  return { tone: "error", title: "That did not work", message: error.message };
}

function syncLabel(link: OfferLink): string | null {
  if (link.sync_state === "pending_add") {
    return "Not pushed";
  }
  if (link.sync_state === "pending_restore") {
    return "Returning";
  }
  if (link.sync_state === "removed_local") {
    return "Removed locally";
  }
  if (link.sync_state === "removed_remote" || link.sync_state === "removed_synced") {
    return "Removed on tracker";
  }
  if (link.status === "disabled") {
    return "Disabled";
  }
  return null;
}

function filterLine(filter: Stream["filters"][number]): string {
  const payload = Array.isArray(filter.payload)
    ? filter.payload.join(", ")
    : filter.payload === undefined
      ? ""
      : String(filter.payload);
  return [filter.name, filter.mode, payload].filter(Boolean).join(" · ");
}

export function StreamEditor() {
  const { id = "" } = useParams();
  const [campaign, setCampaign] = useState<Campaign | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError(null);
    getCampaign(id)
      .then((value) => {
        if (active) {
          setCampaign(value);
        }
      })
      .catch((reason: unknown) => {
        if (active) {
          setLoadError(reason instanceof Error ? reason.message : "Could not load the campaign.");
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    getHealth()
      .then((value) => {
        if (active) {
          setHealth(value);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [id]);

  const dirty = campaign?.streams.some((stream) => stream.dirty) ?? false;

  useEffect(() => {
    if (!dirty) {
      return;
    }
    const onLeave = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onLeave);
    return () => window.removeEventListener("beforeunload", onLeave);
  }, [dirty]);

  async function run(action: () => Promise<Campaign>) {
    setBusy(true);
    setInfo(null);
    try {
      setCampaign(await action());
      setNotice(null);
    } catch (reason) {
      if (reason instanceof ApiError) {
        if (reason.campaign) {
          setCampaign(reason.campaign);
        }
        setNotice(noticeFor(reason));
      } else {
        setNotice({
          tone: "error",
          title: "That did not work",
          message: "The request failed before the API answered.",
        });
      }
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <section className="panel">
        <p className="muted">Loading campaign…</p>
      </section>
    );
  }

  if (!campaign) {
    return (
      <section className="panel">
        <p className="banner error" role="alert">
          {loadError ?? "Campaign was not found."}
        </p>
        <Link to="/">Back to campaigns</Link>
      </section>
    );
  }

  const binding =
    campaign.domain_id === null
      ? "Keitaro did not report a domain for this campaign."
      : campaign.domain_binding_confirmed
        ? `Domain ${campaign.domain_id} was confirmed by Keitaro.`
        : `Domain ${campaign.domain_id} was sent. Keitaro did not confirm it, so the binding is unconfirmed.`;

  return (
    <section aria-busy={busy}>
      <div className="panel campaign-head">
        <div>
          <p className="kicker">
            <Link to="/">Campaigns</Link>
          </p>
          <h1>{campaign.name}</h1>
          <p className="meta">
            {campaign.geo ?? "Imported"} · tracker {campaign.keitaro_campaign_id ?? "—"} · alias{" "}
            {campaign.alias ?? "—"} · {campaign.status}
          </p>
          <p className="hint">{binding}</p>
        </div>
        <div className="head-actions">
          {dirty ? (
            <p className="pill unsaved">Unsaved changes</p>
          ) : (
            <p className="pill saved">Saved</p>
          )}
          <button
            className="button secondary"
            type="button"
            disabled={busy || dirty}
            onClick={() => run(() => fetchCampaign(campaign.id))}
          >
            Fetch from Keitaro
          </button>
          {dirty ? (
            <p className="hint">Fetch waits until you push or cancel. It will not discard a draft.</p>
          ) : null}
          {busy ? <p role="status">Working…</p> : null}
        </div>
      </div>

      {notice ? (
        <div className={`banner ${notice.tone}`} role="alert">
          <strong>{notice.title}</strong>
          <p>{notice.message}</p>
          {notice.detail ? <p>{notice.detail}</p> : null}
        </div>
      ) : null}
      {info ? (
        <p className="banner info" role="status">
          {info}
        </p>
      ) : null}

      <div className="streams">
        {campaign.streams.map((stream) =>
          stream.schema === "landings" ? (
            <OfferStream
              key={stream.id}
              stream={stream}
              busy={busy}
              demo={health?.keitaro === "fake"}
              onAction={run}
              onInfo={setInfo}
            />
          ) : (
            <RedirectStream key={stream.id} stream={stream} />
          ),
        )}
      </div>
    </section>
  );
}

function RedirectStream({ stream }: { stream: Stream }) {
  return (
    <article className="panel stream">
      <header>
        <h2>{stream.name}</h2>
        <p className="meta">
          Position {stream.position} · {stream.stream_type} · redirect
        </p>
      </header>
      <p>{stream.action_payload || "No redirect URL"}</p>
      {stream.filters.length > 0 ? (
        <ul className="filters">
          {stream.filters.map((filter, index) => (
            <li key={`${filter.name ?? "filter"}-${index}`}>{filterLine(filter)}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">No filters stored.</p>
      )}
      <p className="hint">Offer shares are edited on landing streams only.</p>
    </article>
  );
}

function OfferStream({
  stream,
  busy,
  demo,
  onAction,
  onInfo,
}: {
  stream: Stream;
  busy: boolean;
  demo: boolean;
  onAction: (action: () => Promise<Campaign>) => Promise<void>;
  onInfo: (message: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<{ id: number; name: string }[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const links = displayOrder(stream.links);
  const total = activeShareTotal(stream.links);

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setHits([]);
      setSearchError(null);
      setSearching(false);
      return;
    }
    const controller = new AbortController();
    setSearching(true);
    searchOffers(trimmed, stream.id, controller.signal)
      .then((rows) => {
        setHits(rows);
        setSearchError(null);
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === "AbortError") {
          return;
        }
        if (reason instanceof ApiError && reason.code === "unavailable") {
          setSearchError(reason.message);
          return;
        }
        setSearchError(reason instanceof Error ? reason.message : "Search failed.");
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setSearching(false);
        }
      });
    return () => controller.abort();
  }, [query, stream.id]);

  return (
    <article className="panel stream editor">
      <header className="stream-head">
        <div>
          <h2>{stream.name}</h2>
          <p className="meta">
            Position {stream.position} · {stream.stream_type} · offers
            {stream.keitaro_stream_id ? ` · stream ${stream.keitaro_stream_id}` : ""}
          </p>
        </div>
        {stream.dirty ? (
          <div className="inline">
            <button
              className="button"
              type="button"
              disabled={busy}
              onClick={() => onAction(() => pushStream(stream.id))}
            >
              Push to Keitaro
            </button>
            <button
              className="button secondary"
              type="button"
              disabled={busy}
              onClick={() => onAction(() => cancelStream(stream.id))}
            >
              Cancel
            </button>
          </div>
        ) : (
          <p className="pill saved">In sync</p>
        )}
      </header>

      <p className={total === 100 ? "share-total" : "share-total odd"}>
        Active shares sum to {total}.
        {total === 100 ? "" : " Fetch copies tracker shares and does not renormalise them."}
      </p>

      {links.length === 0 ? <p className="empty">This stream has no offers yet.</p> : null}

      <ul className="offers">
        {links.map((link) => {
          const label = syncLabel(link);
          return (
            <li key={link.id} className={link.status === "active" ? "offer" : "offer quiet"}>
                <div className="offer-main">
                  <div className="meter" aria-hidden="true">
                    <div className="share" style={{ width: `${Math.min(link.share, 100)}%` }} />
                  </div>
                <div>
                  <p className="offer-name">
                    {link.name || `Offer ${link.offer_id}`}
                    {link.pinned ? <span className="tag">Pinned</span> : null}
                  </p>
                  <p className="meta">
                    #{link.offer_id}
                    {label ? ` · ${label}` : ""}
                  </p>
                </div>
              </div>
              <p className="percent">{link.share}</p>
              <div className="inline">
                {link.status === "active" ? (
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        onAction(() =>
                          link.pinned ? unpinLink(stream.id, link.id) : pinLink(stream.id, link.id),
                        )
                      }
                    >
                      {link.pinned ? "Unpin" : "Pin"}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onAction(() => removeLink(stream.id, link.id))}
                    >
                      Remove
                    </button>
                  </>
                ) : null}
                {link.status === "removed" ? (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onAction(() => bringBack(stream.id, link.id))}
                  >
                    Bring back
                  </button>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>

      <form
        className="search"
        onSubmit={(event) => {
          event.preventDefault();
          if (busy || hits.length !== 1) {
            return;
          }
          const offerId = hits[0].id;
          setQuery("");
          void onAction(() => addOffer(stream.id, offerId));
        }}
      >
        <label htmlFor={`search-${stream.id}`}>Add an offer</label>
        <input
          id={`search-${stream.id}`}
          value={query}
          placeholder="Name or id, at least 2 characters"
          onChange={(event) => setQuery(event.target.value)}
        />
        {searching ? <p className="hint">Searching…</p> : null}
        {searchError ? (
          <p className="banner error" role="alert">
            {searchError}
          </p>
        ) : null}
        {query.trim().length >= 2 && !searching && hits.length === 0 && !searchError ? (
          <p className="muted">No matching offers that are not already on this stream.</p>
        ) : null}
        {hits.length === 1 ? <p className="hint">Enter adds this offer.</p> : null}
        {hits.length > 1 ? <p className="hint">Choose Add on a result. Enter will not guess.</p> : null}
        {hits.length > 0 ? (
          <ul className="hits">
            {hits.map((hit) => (
              <li key={hit.id}>
                <span>
                  #{hit.id} {hit.name}
                </span>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setQuery("");
                    void onAction(() => addOffer(stream.id, hit.id));
                  }}
                >
                  Add
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </form>

      {demo && stream.keitaro_stream_id ? (
        <div className="demo">
          <p className="hint">Demo controls. They change the in-memory tracker only.</p>
          <div className="inline">
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                if (!stream.keitaro_stream_id) {
                  return;
                }
                try {
                  await divergeDemoStream(stream.keitaro_stream_id);
                  onInfo(
                    stream.dirty
                      ? "The tracker stream was replaced with offer 108 at 100%. Push now to see the conflict."
                      : "The tracker stream now has offer 108 at 100%. Fetch loads it. Editing before that fetch makes the next push conflict.",
                  );
                } catch (reason) {
                  onInfo(reason instanceof Error ? reason.message : "Could not diverge the stream.");
                }
              }}
            >
              Simulate external edit
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                try {
                  await armDemoFault("PUT", `/streams/${stream.keitaro_stream_id}`, 422);
                  onInfo("The next push will be rejected once. The draft stays local.");
                } catch (reason) {
                  onInfo(reason instanceof Error ? reason.message : "Could not arm the fault.");
                }
              }}
            >
              Reject the next push
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                try {
                  await armDemoFault("PUT", `/streams/${stream.keitaro_stream_id}`, 500);
                  onInfo("The next push will time out once. The draft stays local.");
                } catch (reason) {
                  onInfo(reason instanceof Error ? reason.message : "Could not arm the fault.");
                }
              }}
            >
              Time out the next push
            </button>
          </div>
        </div>
      ) : null}
    </article>
  );
}
