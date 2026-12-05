import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

import { expectAccessible } from "./a11y";

test.describe.configure({ mode: "serial" });

test("shows an empty mirror, then opens the seeded demo", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("No campaigns are mirrored yet.")).toBeVisible();
  await expectAccessible(page);

  await page.getByLabel("Open a tracker campaign").fill("510");
  await page.getByRole("button", { name: "Open" }).click();

  await expect(page.getByRole("heading", { name: "Harbor demo" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "AU redirect" })).toBeVisible();
  await expect(page.getByText("country · accept · AU")).toBeVisible();
  await expect(page.getByText("https://www.google.com/")).toBeVisible();
  await expect(page.getByText("Northwind Serum")).toBeVisible();
  await expect(page.getByText("Harbor Tonic")).toBeVisible();
  await expect(page.getByText("Paper Lantern")).toBeVisible();
  await expect(page.getByText("Active shares sum to 100.")).toBeVisible();
  await expect(page.getByText("Saved").first()).toBeVisible();
  await expectAccessible(page);

  await page.screenshot({ path: "../demo/editor.png", fullPage: true });
});

test("reuses the idempotency key when the create response is lost", async ({ page }) => {
  const keys: string[] = [];
  await page.route("**/api/campaigns", async (route) => {
    if (route.request().method() !== "POST") {
      await route.continue();
      return;
    }
    const key = route.request().headers()["idempotency-key"] ?? "";
    keys.push(key);
    if (keys.length === 1) {
      await route.abort("failed");
      return;
    }
    await route.continue();
  });
  await page.goto("/campaigns/new");
  await page.getByLabel("Name").fill("Retry lane");
  await page.getByLabel("Country GEO").fill("AU");
  await page.getByLabel("Offer id").fill("101");
  await page.getByRole("button", { name: "Create campaign" }).click();
  await expect(page.getByText("Could not create the campaign.")).toBeVisible();
  await page.getByRole("button", { name: "Create campaign" }).click();
  await expect(page.getByRole("heading", { name: "Retry lane" })).toBeVisible();
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBe(keys[1]);
  expect(keys[0]?.length).toBeGreaterThan(0);
});

test("creates a campaign with a filtered redirect and a fallback offer", async ({ page }) => {
  await page.goto("/campaigns/new");
  await expect(page.getByRole("heading", { name: "Create campaign" })).toBeVisible();
  await expectAccessible(page);
  await page.getByLabel("Name").fill("South quay");
  await page.getByLabel("Country GEO").fill("AU");
  await page.getByLabel("Offer id").fill("101");
  await page.getByRole("button", { name: "Create campaign" }).click();

  await expect(page.getByRole("heading", { name: "South quay" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "AU redirect" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Fallback offer" })).toBeVisible();
  await expect(page.getByText("https://www.google.com/")).toBeVisible();
  await expect(page.getByText("country · accept · AU")).toBeVisible();
  await expect(page.getByText("Northwind Serum")).toBeVisible();
  await expect(page.getByText("Active shares sum to 100.")).toBeVisible();
  await expect(page.getByText("Unconfirmed", { exact: false })).toBeVisible();
});

test("adds a single search match with Enter", async ({ page, request }) => {
  const id = await createCampaign(request, "Enter lane");
  await page.goto(`/campaigns/${id}`);
  await page.getByLabel("Add an offer").fill("alba");
  await expect(page.getByText("Enter adds this offer.")).toBeVisible();
  await page.getByLabel("Add an offer").press("Enter");
  await expect(page.getByText("Alba Cream")).toBeVisible();
  await expect(page.getByText("Unsaved changes")).toBeVisible();
});

test("keeps an unpublished add across reload and drops it on cancel", async ({ page, request }) => {
  const id = await createCampaign(request, "Reload lane");
  await page.goto(`/campaigns/${id}`);
  await addOffer(page, "alba");
  await expect(page.getByText("Alba Cream")).toBeVisible();
  await expect(page.getByText("Unsaved changes")).toBeVisible();

  await page.reload();
  await expect(page.getByText("Alba Cream")).toBeVisible();
  await expect(page.getByText("Unsaved changes")).toBeVisible();

  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByText("Alba Cream")).toHaveCount(0);
  await expect(page.getByText("In sync")).toBeVisible();
});

test("removes, brings back, pins, and pushes", async ({ page, request }) => {
  const id = await createCampaign(request, "Edit lane");
  await page.goto(`/campaigns/${id}`);
  await page.getByRole("button", { name: "Pin" }).click();
  await expect(page.getByText("Pinned")).toBeVisible();
  await expect(page.getByText("In sync")).toBeVisible();
  await page.getByRole("button", { name: "Unpin" }).click();
  await expect(page.getByText("Pinned")).toHaveCount(0);

  await addOffer(page, "balm");
  await expect(page.getByText("Cinder Balm")).toBeVisible();
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  await page.getByRole("button", { name: "Push to Keitaro" }).click();
  await expect(page.getByText("In sync")).toBeVisible();

  const cinder = page.locator(".offer", { hasText: "Cinder Balm" });
  await cinder.getByRole("button", { name: "Remove" }).click();
  await expect(cinder.getByText("Removed locally")).toBeVisible();
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  await cinder.getByRole("button", { name: "Bring back" }).click();
  await expect(cinder.getByText("Removed locally")).toHaveCount(0);
  await expect(page.getByText("In sync")).toBeVisible();
});

test("shows a sync error and keeps the draft when push fails", async ({ page, request }) => {
  const id = await createCampaign(request, "Fault lane");
  await page.goto(`/campaigns/${id}`);
  await addOffer(page, "joint");
  await page.getByRole("button", { name: "Reject the next push" }).click();
  await expect(page.getByText("The next push will be rejected once.")).toBeVisible();
  await page.getByRole("button", { name: "Push to Keitaro" }).click();
  await expect(page.getByText("The tracker did not accept the change")).toBeVisible();
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  await expect(page.getByText("North Joint")).toBeVisible();

  await page.getByRole("button", { name: "Time out the next push" }).click();
  await page.getByRole("button", { name: "Push to Keitaro" }).click();
  await expect(page.getByText("Keitaro is unavailable")).toBeVisible();
  await expect(page.getByText("Unsaved changes")).toBeVisible();
});

test("refuses to push over an external edit", async ({ page, request }) => {
  const id = await createCampaign(request, "Conflict lane");
  await page.goto(`/campaigns/${id}`);
  await addOffer(page, "note");
  await page.getByRole("button", { name: "Simulate external edit" }).click();
  await expect(page.getByText("Push now to see the conflict.")).toBeVisible();
  await page.getByRole("button", { name: "Push to Keitaro" }).click();
  await expect(page.getByText("Keitaro changed this stream")).toBeVisible();
  await expect(page.getByRole("button", { name: "Fetch from Keitaro" })).toBeDisabled();

  await page.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "Fetch from Keitaro" }).click();
  await expect(page.getByText("North Joint")).toBeVisible();
  await expect(page.getByText("In sync")).toBeVisible();
});

async function createCampaign(request: APIRequestContext, name: string): Promise<string> {
  const response = await request.post("http://127.0.0.1:8000/api/campaigns", {
    data: { name, geo: "AU", offer_id: 101 },
    headers: { "Idempotency-Key": `e2e-${name.replace(/\s+/g, "-").toLowerCase()}` },
  });
  expect(response.ok()).toBeTruthy();
  const body = (await response.json()) as { campaign: { id: string } };
  return body.campaign.id;
}

async function addOffer(page: Page, query: string): Promise<void> {
  await page.getByLabel("Add an offer").fill(query);
  const hit = page.locator(".hits li").first();
  await expect(hit).toBeVisible();
  await hit.getByRole("button", { name: "Add" }).click();
}
