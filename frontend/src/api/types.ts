export type OfferLink = {
  id: string;
  offer_id: number;
  name: string;
  share: number;
  pinned: boolean;
  status: "active" | "removed" | "disabled";
  sync_state: string;
  creation_order: number;
  keitaro_link_id: number | null;
};

export type StreamFilter = {
  name?: string;
  mode?: string;
  payload?: unknown;
};

export type Stream = {
  id: string;
  keitaro_stream_id: number | null;
  name: string;
  position: number;
  stream_type: string;
  schema: string;
  action_type: string;
  action_payload: string;
  role: string;
  filters: StreamFilter[];
  dirty: boolean;
  links: OfferLink[];
};

export type Campaign = {
  id: string;
  name: string;
  geo: string | null;
  seed_offer_id: number | null;
  keitaro_campaign_id: number | null;
  domain_id: number | null;
  domain_binding_confirmed: boolean;
  group_id: number | null;
  traffic_source_id: number | null;
  alias: string | null;
  status: string;
  streams: Stream[];
};

export type OperationStep = {
  name: string | null;
  status: string | null;
  error: string | null;
};

export type Operation = {
  id: string;
  kind: string;
  status: string;
  steps: OperationStep[];
  error: string | null;
  unverifiable: string[];
};

export type CreateResult = {
  operation: Operation;
  campaign: Campaign | null;
  error: { code: string; message: string; details: Record<string, unknown> } | null;
};

export type SearchHit = {
  id: number;
  name: string;
};

export type Health = {
  status: string;
  mode: string;
  keitaro: string;
  campaign_name_prefix: string;
};

export type ApiFailureBody = {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown>;
  };
  campaign?: Campaign | null;
  operation?: Operation | null;
};
