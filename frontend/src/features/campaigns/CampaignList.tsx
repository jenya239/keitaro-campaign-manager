import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError, listCampaigns, openCampaign } from "../../api/client";
import type { Campaign } from "../../api/types";

export function CampaignList() {
  const navigate = useNavigate();
  const [campaigns, setCampaigns] = useState<Campaign[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [trackerId, setTrackerId] = useState("510");
  const [opening, setOpening] = useState(false);
  const [showLoading, setShowLoading] = useState(false);

  useEffect(() => {
    let active = true;
    listCampaigns()
      .then((rows) => {
        if (active) {
          setCampaigns(rows);
        }
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : "Could not load campaigns.");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (campaigns !== null || error) {
      return;
    }
    const timer = window.setTimeout(() => setShowLoading(true), 300);
    return () => window.clearTimeout(timer);
  }, [campaigns, error]);

  async function onOpen(event: FormEvent) {
    event.preventDefault();
    const id = Number(trackerId);
    if (!Number.isInteger(id) || id <= 0) {
      setError("Enter a positive tracker campaign id.");
      return;
    }
    setOpening(true);
    setError(null);
    try {
      const campaign = await openCampaign(id);
      navigate(`/campaigns/${campaign.id}`);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "Could not open that campaign.");
      setOpening(false);
    }
  }

  return (
    <section className="panel" aria-busy={campaigns === null && !error}>
      <div className="panel-head">
        <div>
          <h1>Campaigns</h1>
          <p className="lede">
            Local mirrors of Keitaro campaigns. Opening or creating one reads the tracker; the list
            itself does not.
          </p>
        </div>
        <Link className="button" to="/campaigns/new">
          Create campaign
        </Link>
      </div>

      {error ? (
        <p className="banner error" role="alert">
          {error}
        </p>
      ) : null}

      {showLoading && campaigns === null && !error ? (
        <p className="muted" role="status">
          Loading campaigns…
        </p>
      ) : null}

      {campaigns?.length === 0 ? (
        <div className="empty">
          <h2>No campaigns yet</h2>
          <p>No campaigns are mirrored yet.</p>
          <p className="muted">
            Use Create campaign above, or open fictional campaign 510. That campaign already has
            three offers on the fallback stream.
          </p>
        </div>
      ) : null}

      {campaigns && campaigns.length > 0 ? (
        <ul className="campaign-list">
          {campaigns.map((campaign) => (
            <li key={campaign.id}>
              <Link to={`/campaigns/${campaign.id}`}>
                <span className="campaign-name">{campaign.name}</span>
                <span className="meta">
                  {campaign.geo ?? "No GEO"} · tracker {campaign.keitaro_campaign_id ?? "—"} ·{" "}
                  {campaign.status}
                  {campaign.streams.some((stream) => stream.dirty) ? " · unsaved changes" : ""}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}

      <form className="open-form" onSubmit={onOpen}>
        <label htmlFor="tracker-id">Open a tracker campaign</label>
        <div className="inline">
          <input
            id="tracker-id"
            autoComplete="off"
            inputMode="numeric"
            value={trackerId}
            onChange={(event) => setTrackerId(event.target.value)}
          />
          <button className="button secondary" type="submit" disabled={opening}>
            {opening ? "Opening…" : "Open"}
          </button>
        </div>
        <p className="hint">510 is the seeded demo campaign. Any other positive id is fetched.</p>
      </form>
    </section>
  );
}
