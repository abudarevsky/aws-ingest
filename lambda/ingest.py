import json, os, uuid, boto3, datetime

s3 = boto3.client("s3")
sqs = boto3.client("sqs")
BUCKET = os.environ["RAW_BUCKET"]
QUEUE_URL = os.environ["QUEUE_URL"]


def handler(event, ctx):
    body_str = event.get("body") or "{}"
    try:
        body = json.loads(body_str)
    except Exception:
        return _resp(400, {"error": "invalid JSON"})

    items = body.get("processed_devices") or []
    if not isinstance(items, list):
        return _resp(400, {"error": "processed_devices must be a list"})

    req_id = str(uuid.uuid4())
    key = f"raw/{datetime.datetime.utcnow():%Y/%m/%d/%H}/{req_id}.json"

    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(body).encode("utf-8"),
        ContentType="application/json",
    )

    sqs.send_message(
        QueueUrl=QUEUE_URL,
        MessageBody=json.dumps({"s3_key": key, "request_id": req_id}),
    )

    return _resp(200, {"request_id": req_id, "items_received": len(items)})


def _resp(code, payload):
    return {
        "statusCode": code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(payload),
    }
