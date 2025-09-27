import os, json, boto3
from boto3.dynamodb.conditions import Key

ddb = boto3.resource('dynamodb')
AGG_TABLE = ddb.Table(os.environ['AGG_TABLE'])


def handler(event, ctx):
    params = event.get('queryStringParameters') or {}
    date = (params.get('date') or '').strip()
    if not date:
        return _resp(400, {"error": "date is required: YYYY-MM-DD"})

    pk = f"date#{date}"
    resp = AGG_TABLE.query(KeyConditionExpression=Key('pk').eq(pk))

    out = []
    for it in resp.get('Items', []):
        # sk format: type#<type>#state#<state>
        parts = it['sk'].split('#')
        typ = parts[1] if len(parts) > 1 else ''
        state = parts[3] if len(parts) > 3 else ''
        out.append({"type": typ, "state": state, "count": int(it.get('count', 0))})

    return _resp(200, {"date": date, "aggregates": out})


def _resp(code, payload):
    return {
        'statusCode': code,
        'headers': {'Content-Type': 'application/json'},
        'body': json.dumps(payload)
    }