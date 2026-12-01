import type { OfferLink } from "../../api/types";

/** Active links first, then share descending, then creation order. Matches M1 display order. */
export function displayOrder(links: OfferLink[]): OfferLink[] {
  return [...links].sort((left, right) => {
    const activity = Number(left.status !== "active") - Number(right.status !== "active");
    if (activity !== 0) {
      return activity;
    }
    if (right.share !== left.share) {
      return right.share - left.share;
    }
    if (left.creation_order !== right.creation_order) {
      return left.creation_order - right.creation_order;
    }
    return left.offer_id - right.offer_id;
  });
}

export function activeShareTotal(links: OfferLink[]): number {
  return links.reduce((sum, link) => (link.status === "active" ? sum + link.share : sum), 0);
}
