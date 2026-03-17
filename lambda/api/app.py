import os
import json
import datetime as dt
from decimal import Decimal
from typing import Any, Dict, List

import boto3
from boto3.dynamodb.conditions import Key

dynamodb = boto3.resource("dynamodb")


def _json_default(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Type {type(obj)} not serializable")


def _safe_limit(event) -> int:
    params = (event or {}).get("queryStringParameters") or {}
    raw = params.get("limit", "7")
    try:
        limit = int(raw)
    except (TypeError, ValueError):
        limit = 7
    return max(1, min(limit, 30))


def _resp(status: int, body: Dict[str, Any], count: int = 0, has_partial_failures: bool = False) -> Dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "public, max-age=60",
            "X-Result-Count": str(count),
            "X-Generated-At": dt.datetime.now(dt.timezone.utc).isoformat(),
            "X-Has-Partial-Failures": str(has_partial_failures).lower(),
        },
        "body": json.dumps(body, default=_json_default),
    }


def handler(event, context):
    table_name = os.getenv("TABLE_NAME")
    if not table_name:
        return _resp(500, {"error": "Missing TABLE_NAME env var"})

    limit = _safe_limit(event)
    table = dynamodb.Table(table_name)

    try:
        resp = table.query(
            KeyConditionExpression=Key("pk").eq("WATCHLIST"),
            ScanIndexForward=False,
            Limit=limit,
        )
        items: List[Dict[str, Any]] = resp.get("Items", [])
        items_sorted = list(reversed(items))

        cleaned_items = []
        for item in items_sorted:
            cleaned_items.append({
                "date": item.get("date", item.get("sk")),
                "ticker": item.get("ticker"),
                "percent_change": float(item.get("percent_change", 0)),
                "closing_price": float(item.get("closing_price", 0)),
                "direction": item.get("direction", "UP"),
                "error_count": int(item.get("error_count", 0)),
            })

        has_partial_failures = any(x["error_count"] > 0 for x in cleaned_items)

        return _resp(
            200,
            {"items": cleaned_items, "count": len(cleaned_items)},
            count=len(cleaned_items),
            has_partial_failures=has_partial_failures,
        )
    except Exception as e:
        return _resp(500, {"error": str(e)})