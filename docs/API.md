# REST API reference

Base address: http://127.0.0.1:5000

Send JSON with `Content-Type: application/json` for POST and PATCH. Errors use `{"error":"message"}`. The local API does not use authentication. Do not expose it publicly.

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | /api/dashboard | Aggregate counts and hourly event series |
| GET | /api/hosts | Hosts, last reported metrics, freshness |
| POST | /api/hosts | Register a host |
| GET | /api/logs | Search and paginate events |
| POST | /api/logs | Ingest event and evaluate rules |
| POST | /api/metrics | Store metric observation |
| GET | /api/rules | All alert rules |
| POST | /api/rules | Create a rule |
| PATCH | /api/rules/:id | Enable or disable rule |
| GET | /api/alerts | List up to 250 incidents, active first |
| PATCH | /api/alerts/:id | Acknowledge or resolve incident |
| GET | /api/alerts/:id/history | List status transitions |
| POST | /api/demo/seed | Add sample environment if no hosts exist |

## Request examples

Register a host with JSON:

```json
{"hostname":"web-local","ip_address":"192.0.2.20","environment":"development"}
```

Environments: production, staging, development. IP address is optional. Hostname is unique (case-insensitive).

Create an alert rule:

```json
{"name":"Repeated timeout","severity":"ERROR","pattern":"timeout","threshold":2,"window_minutes":10}
```

Threshold is 1–1000. Window is 1–1440 minutes. Severity is exact and must be DEBUG, INFO, WARNING, ERROR, or CRITICAL. Empty pattern matches all messages at the selected severity. A rule begins enabled.

Post to /api/logs (replace host_id with a registered host's ID):

```json
{"host_id":1,"severity":"ERROR","source":"http","message":"Request timeout"}
```

Response example: `{"id":42,"alert_ids":[3]}`. The array lists newly created incidents. Existing incident counts are updated without creating new incident IDs.

Post to /api/metrics:

```json
{"host_id":1,"cpu":45.5,"memory":68,"disk":31}
```

Valid metric values are numbers between 0 and 100 inclusive.

Search example:
```
GET /api/logs?host_id=1&severity=ERROR&q=timeout&limit=50&offset=0
```

All five query parameters are optional. The search matches literal substrings of the source or message. Default limit is 100; maximum 500. Response includes items, total, limit and offset.

Disable rule 1:
```
PATCH /api/rules/1
{"enabled":false}
```

Acknowledge incident 1:
```
PATCH /api/alerts/1
{"status":"acknowledged"}
```

Resolve incident 1:
```
PATCH /api/alerts/1
{"status":"resolved"}
```

Resolved incidents cannot be reopened. A new qualifying event may create a new incident.

## Status codes

- 200: Successful read or update.
- 201: Host, event, sample, or rule created.
- 400: Validation failure.
- 404: Incident or rule does not exist.
- 409: Database conflict or integrity violation.
- 413: JSON body exceeds the 32 KB request limit.
