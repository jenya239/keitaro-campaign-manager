import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";

import { ApiError, getHealth } from "../api/client";
import type { Health } from "../api/types";

export function Shell({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<Health | null>(null);
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    getHealth(controller.signal)
      .then((value) => {
        setHealth(value);
        setOffline(false);
      })
      .catch((reason: unknown) => {
        if (reason instanceof DOMException && reason.name === "AbortError") {
          return;
        }
        if (reason instanceof ApiError && reason.status === 0) {
          setOffline(true);
        }
      });
    return () => controller.abort();
  }, []);

  const modeLabel = offline
    ? "API offline"
    : health
      ? health.keitaro === "fake"
        ? "Demo mode"
        : health.keitaro === "configured"
          ? "Live tracker"
          : "Tracker not configured"
      : "Checking API";

  return (
    <div className="shell">
      <header className="topbar">
        <Link className="wordmark" to="/">
          Campaign ledger
        </Link>
        <nav className="nav">
          <NavLink to="/" end>
            Campaigns
          </NavLink>
          <NavLink to="/campaigns/new">New campaign</NavLink>
        </nav>
        <p className={health?.keitaro === "not_configured" || offline ? "mode warn" : "mode"}>
          {modeLabel}
        </p>
      </header>
      {offline ? (
        <p className="banner unavailable" role="alert">
          The API is not reachable. Start the backend, then reload this page.
        </p>
      ) : null}
      {health?.keitaro === "not_configured" ? (
        <p className="banner unavailable" role="status">
          Real mode is selected, but KEITARO_URL or KEITARO_API_KEY is missing. Set both on the
          backend, or switch KEITARO_MODE to fake.
        </p>
      ) : null}
      {health?.campaign_name_prefix ? (
        <p className="banner info" role="status">
          New campaigns are named with the prefix {health.campaign_name_prefix}.
        </p>
      ) : null}
      {children}
    </div>
  );
}
