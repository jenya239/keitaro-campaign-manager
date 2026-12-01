# Demo script

Demo mode, no API key. Start with `docker compose up --build` and open http://localhost:8080. The same path works with the Vite dev server on port 5173.

## Seeded campaign

1. If the list is empty, open tracker campaign **510**. Otherwise open **Harbor demo**.
2. The left stream is a forced redirect to `https://www.google.com/` for country AU.
3. The right stream lists three fictional offers. Shares are 34, 33, and 33. The page says the active total is 100, and the stream is in sync.

## Create

1. New campaign. Name `South quay`, GEO `AU`, offer `101`. Leave domain, group, and source blank.
2. The new campaign has the same two stream shapes. The fallback offer is at share 100.
3. The domain line says the id was sent and was not echoed. That is expected: the campaign response schema has no `domain_id`.

## Edit

1. On the fallback stream, search `balm` and add Cinder Balm. Shares become 50 and 50. The page shows unsaved changes. Reload. The draft is still there.
2. Cancel. The added offer disappears and the stream is in sync.
3. Add the offer again and push. The stream is in sync. Remove it. Bring it back. Bringing it back undoes the unpublished remove, so the stream is clean again without another push.

## Failures

1. Add an offer so the stream is unsaved.
2. **Reject the next push**, then push. The banner is a sync error. The draft is still there.
3. **Time out the next push**, then push. The banner says Keitaro is unavailable. The draft is still there.
4. **Simulate external edit**, then push. Push is refused. The banner shows the last confirmed rows, the tracker rows, and the draft. Fetch stays disabled until you cancel. Cancel, then fetch. The stream shows offer 108.

Cancel does not read the tracker. Fetch does.
