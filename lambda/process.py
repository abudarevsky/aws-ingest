import os, json, hashlib, boto3, datetime
from botocore.exceptions import ClientError

s3 = boto3.client('s3')
ddb = boto3.resource('dynamodb')
BUCKET = os.environ['RAW_BUCKET']
DEVICE_TABLE = ddb.Table(os.environ['DEVICE_TABLE'])
AGG_TABLE = ddb.Table(os.environ['AGG_TABLE'])

# Optional: if dual-writing to OpenSearch, add client here (commented)
# from opensearchpy import OpenSearch, helpers
# OS_ENDPOINT = os.environ.get('OS_ENDPOINT')
# OS_USER = os.environ.get('OS_USER')
# OS_PASS = os.environ.get('OS_PASS')
# os_client = OpenSearch(OS_ENDPOINT, http_auth=(OS_USER, OS_PASS))


def handler(event, ctx):
    for rec in event['Records']:
        msg = json.loads(rec['body'])
        key = msg['s3_key']
        req_id = msg['request_id']

        obj = s3.get_object(Bucket=BUCKET, Key=key)
        payload = json.loads(obj['Body'].read())

        devices = payload.get('processed_devices', [])
        for idx, d in enumerate(devices):
            try:
                _process_one(d, req_id, key, idx)
            except ClientError as ce:
                # Conditional check failed => duplicate; safe to ignore
                if ce.response['Error'].get('Code') != 'ConditionalCheckFailedException':
                    raise


def _process_one(d, req_id, key, idx):
    t = str(d.get('type', '')).strip().lower()
    s = str(d.get('state', '')).strip().lower()
    ts = d.get('timestamp')
    try:
        dt = datetime.datetime.fromisoformat(ts.replace('Z', '+00:00'))
    except Exception:
        return  # skip bad timestamp

    date = dt.date().isoformat()
    eid = _event_id(t, s, ts, req_id, idx)

    DEVICE_TABLE.put_item(
        Item={
            'event_id': eid,
            'type': t,
            'state': s,
            'timestamp_iso': ts,
            'date': date,
            'request_id': req_id,
            'source_key': key
        },
        ConditionExpression='attribute_not_exists(event_id)'
    )

    pk = f"date#{date}"
    sk = f"type#{t}#state#{s}"
    AGG_TABLE.update_item(
        Key={'pk': pk, 'sk': sk},
        UpdateExpression='ADD #c :one SET updated_at = :now',
        ExpressionAttributeNames={'#c': 'count'},
        ExpressionAttributeValues={':one': 1, ':now': datetime.datetime.utcnow().isoformat() + 'Z'}
    )

    # Optional dual-write to OpenSearch (if enabled)
    # helpers.bulk(os_client, [
    #   {"_op_type": "index", "_index": "device-events", "_id": eid,
    #    "_source": {"type": t, "state": s, "timestamp": ts, "date": date}}
    # ])


def _event_id(t, s, ts, req, idx):
    h = hashlib.sha256(f"{t}|{s}|{ts}|{req}|{idx}".encode()).hexdigest()[:32]
    return h