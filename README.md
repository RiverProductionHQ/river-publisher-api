# River Publisher API

**Bulk social media and article publishing API for SaaS, agencies and AI tools** · [Русский](README.ru.md) · [OpenAPI 3.1](openapi.json) · [Calculate pricing](https://riverproduction.ru/produkty/river-publisher/api/#calc) · [Apply for access](https://riverproduction.ru/produkty/river-publisher/api/#apply)

Try bulk autoposting in a local HTTP sandbox. Schedule two social posts (Telegram and VK) and one Telegraph article from a single placement pool. A confirmed delivery to one destination counts once. Publishing one article on two websites uses two placements. No channel caps or per-channel fees.

## Estimate costs

Send `{"posts":8000,"articles":2000}` or `{"units":10000}` to `POST /v1/quote`. Both estimate 11,900 RUB for 30 days. Allocations can change within a package. A channel still requires permission. Check [plans](plans.json) for included volume and extra blocks.

## Try a mixed batch

Use the [sample batch](examples/batch.json) and either client below. Schedule by UTC time, handle a partial failure and reconcile a missing receipt without charging twice. Use an opaque versioned reference for a file in your own storage.

**Demo only.** No accounts, API tokens, external calls or actual posts. All jobs live in memory until you stop the process. Use fictional data. Apply separately for live partner access.

## Run locally

Download this repository or clone it. From the repository directory, run Python 3.11+ with no third-party packages.

```sh
python server.py
```

In a second terminal in the same directory, run either client.

```sh
python examples/client.py
```

```sh
node examples/client.mjs
```

The Node.js example requires Node 20+. On a fresh sandbox, both clients finish with `charged=2`, `held=0` and `available=1`. Run again to check that no new charge is made. Stop the server with Ctrl+C and restart it to reset the ledger. Only bind locally. Do not expose this simulator to a network.

## Try a single request

```sh
curl -s http://127.0.0.1:18787/v1/jobs -H 'Content-Type: application/json' -H 'Idempotency-Key: issue-42-tg-news' -d '{"channel_id":"tg-news","content":"Issue 42","publish_at":"2030-01-02T13:30:00Z","asset_ref":"cover_42_v1"}'
```

Send the same request twice. The first call returns 201 and a job ID. The second returns 200 with the same ID. Change the content while keeping the key and you get 409. Scheduling only records the requested time. Advance the outcome explicitly using `POST /v1/jobs/{id}/simulate` with `{"status":"published"}`. Try `GET /v1/balance` to see your receipt reflected.

## Plan an integration

- [Protocol and state transitions](CONTRACT.md) · [Machine-readable estimates](plans.json) · [Three sample deliveries](examples/batch.json)
- [Python client](examples/client.py) · [JavaScript client](examples/client.mjs) · [River Publisher MCP](https://github.com/RiverProductionHQ/river-publisher-mcp)
- Run `python -m unittest -v` from this directory. Tests use an ephemeral loopback port and cover project scope, retries, concurrent reservations, input checks and estimates.

## Request live access

[Estimate a 30-day package](https://riverproduction.ru/produkty/river-publisher/api/#calc) and [submit an application](https://riverproduction.ru/produkty/river-publisher/api/#apply). The estimate carries over to the form. Provide your project, contact email, destinations, formats, peak rate and, for media, storage type and average file size. Never send tokens, files, private links or customer details.

Save the reference shown after submission. Our target for standard setups is six hours from a complete application, excluding time awaiting approvals. Custom loads and formats require a separate estimate. Applying does not trigger a payment or authorise any posts.

[MIT](LICENSE) covers this repository's example code and sandbox. The hosted service, credentials and brand rights are separate.
