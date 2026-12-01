import type {
  ApiFailureBody,
  Campaign,
  CreateResult,
  Health,
  Operation,
  SearchHit,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly campaign: Campaign | null;
  readonly operation: Operation | null;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown>,
    campaign: Campaign | null,
    operation: Operation | null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.campaign = campaign;
    this.operation = operation;
  }
}

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body === undefined ? {} : { "Content-Type": "application/json" }),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiError(0, "unavailable", "The API could not be reached.", {}, null, null);
  }
  const text = await response.text();
  let body: ApiFailureBody | null = null;
  if (text) {
    try {
      body = JSON.parse(text) as ApiFailureBody;
    } catch {
      body = null;
    }
  }
  if (!response.ok) {
    const error = body?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "http_error",
      error?.message ?? `Request failed (${response.status}).`,
      error?.details ?? {},
      body?.campaign ?? null,
      body?.operation ?? null,
    );
  }
  return body as T;
}

export function getHealth(signal?: AbortSignal): Promise<Health> {
  return send<Health>("/api/health", { signal });
}

export function listCampaigns(): Promise<Campaign[]> {
  return send<Campaign[]>("/api/campaigns");
}

export function getCampaign(id: string): Promise<Campaign> {
  return send<Campaign>(`/api/campaigns/${id}`);
}

export function openCampaign(keitaroCampaignId: number): Promise<Campaign> {
  return send<Campaign>("/api/campaigns/open", {
    method: "POST",
    body: JSON.stringify({ keitaro_campaign_id: keitaroCampaignId }),
  });
}

export function createCampaign(
  input: {
    name: string;
    geo: string;
    offer_id: number;
    domain_id?: number;
    group_id?: number;
    traffic_source_id?: number;
  },
  idempotencyKey: string,
): Promise<CreateResult> {
  return send<CreateResult>("/api/campaigns", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(input),
  });
}

export function resumeOperation(operationId: string): Promise<CreateResult> {
  return send<CreateResult>(`/api/operations/${operationId}/resume`, { method: "POST" });
}

export function searchOffers(
  query: string,
  streamId: string,
  signal?: AbortSignal,
): Promise<SearchHit[]> {
  const params = new URLSearchParams({ q: query, stream_id: streamId });
  return send<SearchHit[]>(`/api/offers?${params.toString()}`, { signal });
}

export function addOffer(streamId: string, offerId: number): Promise<Campaign> {
  return send<Campaign>(`/api/streams/${streamId}/offers`, {
    method: "POST",
    body: JSON.stringify({ offer_id: offerId }),
  });
}

function linkAction(streamId: string, linkId: string, action: string): Promise<Campaign> {
  return send<Campaign>(`/api/streams/${streamId}/links/${linkId}/${action}`, {
    method: "POST",
  });
}

export function removeLink(streamId: string, linkId: string): Promise<Campaign> {
  return linkAction(streamId, linkId, "remove");
}

export function bringBack(streamId: string, linkId: string): Promise<Campaign> {
  return linkAction(streamId, linkId, "bring-back");
}

export function pinLink(streamId: string, linkId: string): Promise<Campaign> {
  return linkAction(streamId, linkId, "pin");
}

export function unpinLink(streamId: string, linkId: string): Promise<Campaign> {
  return linkAction(streamId, linkId, "unpin");
}

export function pushStream(streamId: string): Promise<Campaign> {
  return send<Campaign>(`/api/streams/${streamId}/push`, { method: "POST" });
}

export function cancelStream(streamId: string): Promise<Campaign> {
  return send<Campaign>(`/api/streams/${streamId}/cancel`, { method: "POST" });
}

export function fetchCampaign(id: string): Promise<Campaign> {
  return send<Campaign>(`/api/campaigns/${id}/fetch`, { method: "POST" });
}

export function armDemoFault(method: string, pathContains: string, statusCode: number): Promise<void> {
  return send("/api/demo/faults", {
    method: "POST",
    body: JSON.stringify({
      method,
      path_contains: pathContains,
      status_code: statusCode,
    }),
  });
}

export function divergeDemoStream(keitaroStreamId: number): Promise<void> {
  return send(`/api/demo/streams/${keitaroStreamId}/diverge`, { method: "POST" });
}
