# Serverless Data Ingestion & Metrics — Challenge Solution

This project demonstrates a **scalable, production‑minded backend solution** for data ingestion, asynchronous processing, and aggregated metrics. It is designed to show clear reasoning, AWS best practices, and extensibility.

---

## Problem restated

We need to:

* Provide a **synchronous API** to ingest JSON payloads like:

  ```json
  {
    "processed_devices": [
      { "type": "laptop", "state": "erased", "timestamp": "2023-06-16T13:00:00Z" },
      { "type": "server", "state": "erased", "timestamp": "2023-06-16T12:00:00Z" },
      { "type": "phone",  "state": "erased", "timestamp": "2023-06-16T11:00:00Z" },
      { "type": "phone",  "state": "erasure failed", "timestamp": "2023-06-16T10:00:00Z" },
      { "type": "laptop", "state": "erased", "timestamp": "2023-06-15T10:00:00Z" }
    ]
  }
  ```
* Persist raw data cheaply and durably.
* Process data asynchronously.
* Make **aggregated metrics** (counts grouped by date, type, state) quickly queryable.
* Keep the solution scalable, low‑cost, and easy to extend.

---

## Architecture

![High-level diagram](./highlevel_diagram.png)

### Data flow

1. **Ingestion (sync API)**

   * `POST /ingest` (API Gateway → Lambda).
   * Raw payload stored **as‑is** in **S3** (cheap, durable, lifecycle → Glacier). Raw payloads are initially kept in S3 Standard for fast access during processing, then automatically transitioned to Glacier Instant Retrieval after 30 days to reduce cost while maintaining millisecond restore if needed.
   * A pointer message is enqueued into **SQS**.
   * Response immediately returns `{ request_id, items_received }`.

2. **Processing (async)**

   * `SQS → Lambda` consumes messages.
   * Lambda reads raw from S3, normalizes events, and:

     * Stores each event in **DeviceEvents** (DynamoDB).
     * Updates **Aggregates** (DynamoDB counters) using atomic `ADD` for `{date, type, state}`.
     * Doesn't use Global Secondary Index (GSI) for simplicity and cost reasons
   * This ensures **idempotency** and **O(1) metric queries**.

3. **Querying**

   * `GET /metrics?date=YYYY-MM-DD` → returns aggregates for that date.
   * `GET /metrics?from=2023-06-15&to=2023-06-16` → returns aggregates for that date range.
   * The maximum number of days to return is configured via `MAX_RANGE_DAYS` environment variable.
   * Due to lack of GSI iterates over data range generating keys per one signgle date in the loop
   * Latency: a few ms, predictable at scale.
  
4. **Visualization**
   * React component `MetricsChardCard.tsx` is an example for stacked bar chart to show aggregated statistics by state or type
    
![Chart example](./chart.svg)

### AWS services chosen

* **API Gateway** — simple REST endpoints.
* **Lambda (Python)** — business logic, no servers.
* **S3** — raw payload archive, cheapest tier possible.
* **SQS** — decoupling, durability, retry/DLQ.
* **DynamoDB** — low-latency counters & event storage.
* (Optional) **Amazon OpenSearch Service** — if ELK-style search & dashboards are required.

---

## DynamoDB vs Elasticsearch

| Aspect           | DynamoDB (used here)             | OpenSearch/Elasticsearch (optional) |
| ---------------- | -------------------------------- | ----------------------------------- |
| **Primary use**  | Key-value / counters             | Search & analytics                  |
| **Aggregations** | Precomputed, deterministic, O(1) | On-demand, flexible DSL             |
| **Latency**      | Milliseconds, stable             | Good but cluster-dependent          |
| **Cost at idle** | Near-zero                        | Baseline hourly cost                |
| **Ops overhead** | Minimal                          | Higher (shards, scaling, snapshots) |

### Why DynamoDB for this challenge

* The **metric shape is fixed** (count by date/type/state).
* Precomputation makes reads trivial and cheap.

### When to add OpenSearch

* Need for **ad-hoc queries** or dashboards.
* In that case, the processor can dual-write: DynamoDB for fast API metrics, OpenSearch for flexible analytics.

---

## Aggregate query examples

### DynamoDB (precomputed)

* **PK:** `date#2023-06-16`
* **SK:** `type#phone#state#erased`
* Item: `{ count: 1 }`

Query by date:

```python
resp = agg_table.query(KeyConditionExpression=Key('pk').eq('date#2023-06-16'))
```

Returns all type/state counts for that day.

### OpenSearch (if enabled)

```json
{
  "size": 0,
  "query": {
    "range": { "timestamp": { "gte": "2023-06-15T00:00:00Z", "lte": "2023-06-16T23:59:59Z" } }
  },
  "aggs": {
    "by_date": {
      "date_histogram": { "field": "timestamp", "calendar_interval": "day" },
      "aggs": {
        "by_type": { "terms": { "field": "type" } },
        "by_state": { "terms": { "field": "state" } }
      }
    }
  }
}
```

---

## Deployment

### Prereqs

* Node.js 18+
* AWS CDK v2: `npm install -g aws-cdk`
* AWS credentials configured

### Bootstrap once

```bash
cd cdk
npx cdk bootstrap
```

### Deploy

```bash
cd cdk
npm install
npx cdk deploy
```

Outputs include API Gateway endpoint.

---

## Demo usage

### Ingest sample

```bash
curl -s -X POST "$API/ingest" \
  -H 'Content-Type: application/json' \
  -d @../events/sample.json | jq
```

### Query metrics

```bash
curl -s "$API/metrics?date=2023-06-16" | jq
```

Expected output:

```json
{
  "date": "2023-06-16",
  "aggregates": [
    { "type": "laptop", "state": "erased", "count": 1 },
    { "type": "server", "state": "erased", "count": 1 },
    { "type": "phone",  "state": "erased", "count": 1 },
    { "type": "phone",  "state": "erasure failed", "count": 1 }
  ]
}
```

---

## Reasoning summary

* **S3** ensures all raw data is preserved cheaply.
* **SQS** decouples ingestion from processing, giving resilience.
* **DynamoDB counters** provide **blazing fast** aggregate reads.
* **OpenSearch** integration is scaffolded but optional, showing awareness of ELK requirements.
* This balance shows scalability, cost‑awareness, and pragmatism.


## Sample generation

* `generate_sample.py` is provided to generate sample data

### Dry run (generate file)

```bash
python generate_sample.py --start-date 2025-09-01 --end-date 2025-09-30 --dry-run
```

### Ingest sample data

```bash
python generate_sample.py --start-date 2025-09-01 --end-date 2025-09-30 --api $API
```


