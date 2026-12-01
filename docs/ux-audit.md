# Heuristic audit

A fresh pass over the three screens against Nielsen's ten heuristics. The pass looked at the running screens, not at the earlier unslop-anything report. Fixes from this pass are in the same change as the axe checks.

## Campaign list

| Heuristic | Read |
|---|---|
| Status | Loading, the empty mirror, and API errors are visible. Demo mode is in the header. The list did not say when a mirror had an unpublished draft. |
| Real world | "Tracker campaign" and the numeric id match how someone already uses Keitaro. |
| Control | Create and Open are the two ways in. Nothing is modal. |
| Consistency | The same buttons and banners as the other screens. |
| Error prevention | A non-positive id is rejected before the request. 510 is filled in, so the demo id does not have to be remembered. |
| Recognition | Campaign name, GEO, tracker id, and status are on the row. |
| Flexibility | Create, or open any positive tracker id. |
| Minimal | The list is the task. |
| Recovery | A failed open stays on the form with the id still editable and the button usable again. |
| Help | The lede says the list is the local mirror and does not scan Keitaro. |

**Fix.** A row with a dirty stream now ends with "unsaved changes".

## Create campaign

| Heuristic | Read |
|---|---|
| Status | The button says Creating…. A failed operation lists its steps. |
| Real world | Name, country, offer, domain, group, and source are the inputs the tracker needs. |
| Control | Campaigns in the header leaves the form. Nothing has been sent, so leaving drops the typed values. That is accepted: the form is short and there is no remote draft to lose. |
| Consistency | Errors use the same alert banner as the editor. |
| Error prevention | Required fields, a two-letter GEO check, and positive ids are checked before the request. Blank domain, group, and source are explained as "first valid", not as "required". |
| Recognition | Placeholders name the fallback. They are not the labels. |
| Flexibility | Explicit ids or the catalogue defaults. |
| Minimal | One form, one action. |
| Recovery | The alert says what was wrong. Resume is offered when an operation was stored. The alert was not tied to the field. |
| Help | The introduction says what the two streams will be. Demo ids are written under the form. |

**Fix.** The alert is `create-error`. The field that failed is `aria-invalid` and points at that alert.

## Stream editor

| Heuristic | Read |
|---|---|
| Status | Saved, unsaved, in sync, the active share total, and per-offer sync labels are on the page. A request in flight only disabled buttons. |
| Real world | Remove, bring back, pin, push, and cancel are the recorded actions. Shares are the content. |
| Control | Cancel restores the last confirmed snapshot and does not read Keitaro. Fetch is refused while a draft exists, and the page says why. Bring back undoes a remove. No extra confirm dialog, because the action is reversible. |
| Consistency | Redirect streams stay read-only. Landing streams are the only ones with offer controls. |
| Error prevention | Enter adds an offer only when the search has one match. Several matches required a click with no explanation. |
| Recognition | Search shows the offer id and name. Pins and removed offers are words, not only colour. |
| Flexibility | Search by name or id. Demo controls are labeled as demo and are absent in real mode. |
| Minimal | The redirect stream is a short card. The offer list is the work. |
| Recovery | A rejected push and a timeout say the draft is still local. A conflict says push was not sent, names cancel, and keeps fetch disabled until the draft is gone. |
| Help | The domain line says whether Keitaro confirmed the binding. A share total other than 100 says fetch does not renormalise. |

**Fix.** While a request runs, the page is `aria-busy` and says Working…. Several search matches say to choose Add, and that Enter will not guess.

## Left as they are

- No confirmation before Remove. Bring back is the undo, including after a push (the offer returns as pending until the next push).
- Leaving the create form does not warn. No remote change exists yet.
- The conflict text is long. It is the recovery instruction, and shortening it would hide the three sets of shares.
