import os
import json
import datetime as dt
import boto3
from boto3.dynamodb.conditions import Key

ddb = boto3.resource('dynamodb')
AGG_TABLE = ddb.Table(os.environ['AGG_TABLE'])

# Safety cap to avoid accidental huge scans via API
MAX_DAYS = int(os.getenv('MAX_RANGE_DAYS', '60'))  # override via env var if needed


def handler(event, ctx):
    qs = event.get('queryStringParameters') or {}

    date = (qs.get('date') or '').strip()
    date_from = (qs.get('from') or '').strip()
    date_to = (qs.get('to') or '').strip()

    # Backward-compatible single-day mode
    if date and not (date_from or date_to):
        return _resp(200, {
            "date": date,
            "aggregates": _query_one_day(date)
        })

    # Range mode: require from & to (inclusive). Allow just "from" = "to".
    if not date_from:
        return _resp(400, {"error": "Provide either ?date=YYYY-MM-DD or both ?from=YYYY-MM-DD&to=YYYY-MM-DD"})

    if not date_to:
        date_to = date_from

    try:
        d_from = dt.date.fromisoformat(date_from)
        d_to = dt.date.fromisoformat(date_to)
    except ValueError:
        return _resp(400, {"error": "Invalid date format. Use YYYY-MM-DD"})

    if d_to < d_from:
        return _resp(400, {"error": "`to` must be >= `from`"})

    # Guard against very large ranges
    days = (d_to - d_from).days + 1
    if days > MAX_DAYS:
        return _resp(400, {"error": f"Range too large. Max {MAX_DAYS} days."})

    # Aggregate results day by day
    results = []  # [{date, type, state, count}]
    cur = d_from
    while cur <= d_to:
        cur_iso = cur.isoformat()
        rows = _query_one_day(cur_iso)
        for r in rows:
            results.append({"date": cur_iso, **r})
        cur += dt.timedelta(days=1)

    return _resp(200, {
        "from": date_from,
        "to": date_to,
        "days": days,
        "aggregates": results
    })


def _query_one_day(date_iso: str):
    """Query Aggregates table for a single YYYY-MM-DD; return [{type, state, count}]."""
    pk = f"date#{date_iso}"
    data = []
    # handle pagination just in case the day has many buckets
    last_key = None
    while True:
        kwargs = {"KeyConditionExpression": Key('pk').eq(pk)}
        if last_key:
            kwargs['ExclusiveStartKey'] = last_key
        resp = AGG_TABLE.query(**kwargs)
        for it in resp.get('Items', []):
            # sk pattern: type#<type>#state#<state>
            parts = it['sk'].split('#')
            typ = parts[1] if len(parts) > 1 else ''
            state = parts[3] if len(parts) > 3 else ''
            data.append({
                "type": typ,
                "state": state,
                "count": int(it.get('count', 0))
            })
        last_key = resp.get('LastEvaluatedKey')
        if not last_key:
            break
    return data


def _resp(code, payload):
    return {
        "statusCode": code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload)
    }
