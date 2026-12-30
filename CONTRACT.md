# River Publisher API 0.2.0 · sandbox contract

Use [OpenAPI](openapi.json) at `http://127.0.0.1:18787`. No production host is defined. POST bodies are UTF-8 JSON objects up to 16 KiB, with no duplicate fields. No authentication is implemented. Do not use real credentials.

| Request | Behaviour |
| --- | --- |
| POST /v1/jobs/validate | Check a destination, content, timestamp and optional asset reference. No hold. |
| POST /v1/jobs | Require a per-project Idempotency-Key. Atomically hold one unit and return 201. Exact replay returns current status with 200 even if the balance is zero. |
| GET /v1/jobs/{id} | Read the latest state, revision and simulated receipt. |
| POST /v1/jobs/{id}/cancel | Send `{}` before dispatch. Cancelled jobs release the hold. |
| POST /v1/jobs/{id}/simulate | Set a simulated outcome using `{"status":"failed"}` etc. Exclusive to this sandbox. |
| GET /v1/balance | Read charged, held and available counts. Each project starts with three units. |
| POST /v1/quote | Send `{"posts":8000,"articles":2000}` or a total `{"units":10000}` for 30 days. A legacy `channels` count alongside `units` is ignored for pricing. Cheapest eligible bundle with optional 1,000-unit blocks, or `custom`. No order. |

`X-Demo-Project` selects fictional fixtures. Default `alpha` allows posts to `tg-news`, `tg-city`, `vk-news` and `max-news`. For articles set `kind` to `article`, include a title (1–200 characters), body in `content` (1–10,000 characters), `publish_at` and a `channel_id` from `telegraph-news`, `blogger-news`, `wp-news`, `ghost-news` or `forem-news`. Post jobs default to `kind=post` and allow up to 1,000 characters. These limits and fictional IDs apply to the demo. No package caps the number of connected destinations. All delivery types reserve one unit in the same project pool. Project `beta` allows only `tg-news`. This header is a test selector, never a permission mechanism. Use one key per destination per intended delivery. Validation precedes the replay check. An edited valid payload under the same key, empty balance, 10,000 retained jobs per project or a state conflict returns 409. A disallowed destination returns 403. A job outside the selected project returns 404.

## Receipts

| Initial state | Allowed next states | Balance |
| --- | --- | --- |
| scheduled | published, failed, cancelled, uncertain | one held |
| uncertain | published, failed, unresolved | one held |
| published | final | one charged, with a mock receipt |
| failed, cancelled, unresolved | final | released |

Repeating the current outcome is a no-op. No job is automatically dispatched or retried. Simulating `unresolved` represents 24 hours elapsed without a conclusive answer. Release the unit and escalate for review without automatic resubmission or late charges.

## Before using a real publishing service

Use a separate grant from the owner for each destination. Check it again at dispatch. VK here models community wall text only. Telegram can also reference an immutable customer-owned photo version, for example `cover_42_v1`. The sandbox never resolves or downloads it. A live adapter would need a registered origin, short-lived read access, size checks and per-destination rate limits. An asset reference does not authorise publishing.

Production would also require persistent transactional reservations, verified platform receipts, revocation, actual scheduling and reconciliation. The local demo deliberately has no such connections. Do not run it as a hosted service.
