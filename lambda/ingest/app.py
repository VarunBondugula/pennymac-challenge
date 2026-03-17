import os
import json
import time
import hashlib
import datetime as dt
from decimal import Decimal
from typing import Dict, Any, Tuple, Optional, List

import boto3
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

dynamodb = boto3.resource("dynamodb")
secretsmanager = boto3.client("secretsmanager")
s3 = boto3.client("s3")

WATCHLIST_PK = "WATCHLIST"


def _json_default(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Type {type(obj)} not serializable")


def _log(msg: str, **kwargs) -> None:
    payload = {"message": msg, **kwargs}
    print(json.dumps(payload, default=_json_default))


def _get_env(name: str, default: Optional[str] = None) -> str:
    val = os.getenv(name, default)
    if val is None:
        raise RuntimeError(f"Missing required env var: {name}")
    return val


def _target_market_date(now_utc: dt.datetime) -> str:
    d = now_utc.date()
    weekday = d.weekday()

    # Weekend / Monday handling
    if weekday == 5:  
        return (d - dt.timedelta(days=1)).isoformat()
    if weekday == 6:  
        return (d - dt.timedelta(days=2)).isoformat()

    market_close_utc_hour = 21
    if now_utc.hour >= market_close_utc_hour:
        return d.isoformat()

    if weekday == 0:
        return (d - dt.timedelta(days=3)).isoformat()

    return (d - dt.timedelta(days=1)).isoformat()


def _read_api_key() -> str:
    env_key = os.getenv("MASSIVE_API_KEY")
    if env_key:
        return env_key.strip()

    secret_name = _get_env("SECRET_NAME")
    resp = secretsmanager.get_secret_value(SecretId=secret_name)
    secret_value = resp.get("SecretString", "").strip()

    if not secret_value:
        raise RuntimeError("SecretString was empty")

    return secret_value


def _fetch_open_close(api_base: str, api_key: str, ticker: str, date_str: str) -> Dict[str, Any]:
    url = f"{api_base}/v1/open-close/{ticker}/{date_str}?adjusted=true&apiKey={api_key}"
    headers = {"User-Agent": "pennymac-tre-challenge/1.0"}

    last_err = None
    for attempt in range(1, 5):
        try:
            req = Request(url, headers=headers, method="GET")
            with urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            last_err = f"HTTPError {e.code}"
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(0.8 * attempt)
                continue
            raise
        except URLError as e:
            last_err = f"URLError {str(e)}"
            time.sleep(0.8 * attempt)
        except Exception as e:
            last_err = f"Exception {str(e)}"
            time.sleep(0.8 * attempt)

    raise RuntimeError(f"Failed to fetch data for {ticker} after retries: {last_err}")


def _pct_change(open_price: float, close_price: float) -> float:
    if open_price == 0:
        return 0.0
    return ((close_price - open_price) / open_price) * 100.0


def _put_raw_snapshot(bucket: str, date_str: str, ticker: str, payload: Dict[str, Any]) -> Tuple[str, str]:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    raw_hash = hashlib.sha256(raw).hexdigest()
    key = f"raw/{date_str}/{ticker}.json"
    s3.put_object(Bucket=bucket, Key=key, Body=raw, ContentType="application/json")
    return key, raw_hash


def _to_decimal(value: float, places: int = 6) -> Decimal:
    return Decimal(str(round(float(value), places)))


def handler(event, context):
    table_name = _get_env("TABLE_NAME")
    raw_bucket = _get_env("RAW_BUCKET")
    api_base = _get_env("API_BASE_URL", "https://api.massive.com")
    watchlist_csv = _get_env("WATCHLIST", "AAPL,MSFT,GOOGL,AMZN,TSLA,NVDA")

    now_utc = dt.datetime.now(dt.timezone.utc)
    date_str = _target_market_date(now_utc)

    tickers = [t.strip().upper() for t in watchlist_csv.split(",") if t.strip()]
    if not tickers:
        raise RuntimeError("WATCHLIST is empty")

    api_key = _read_api_key()
    table = dynamodb.Table(table_name)

    results: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    for t in tickers:
        try:
            data = _fetch_open_close(api_base, api_key, t, date_str)

            open_price = data.get("open", data.get("o"))
            close_price = data.get("close", data.get("c"))

            if open_price is None or close_price is None:
                raise ValueError(f"Missing open/close in response keys={list(data.keys())[:12]}")

            open_price = float(open_price)
            close_price = float(close_price)
            pct = _pct_change(open_price, close_price)

            s3_key, raw_hash = _put_raw_snapshot(raw_bucket, date_str, t, data)

            results.append({
                "ticker": t,
                "open": open_price,
                "close": close_price,
                "pct_change": pct,
                "raw_s3_key": s3_key,
                "raw_hash": raw_hash,
            })
        except Exception as e:
            errors.append({"ticker": t, "error": str(e)})
            _log("ticker_fetch_failed", ticker=t, error=str(e))

    if not results:
        _log("ingest_failed_all", date=date_str, errors=errors)
        raise RuntimeError("All tickers failed to fetch")

    winner = max(results, key=lambda r: abs(r["pct_change"]))

    item = {
        "pk": WATCHLIST_PK,
        "sk": date_str,
        "date": date_str,
        "ticker": winner["ticker"],
        "percent_change": _to_decimal(winner["pct_change"]),
        "closing_price": _to_decimal(winner["close"]),
        "open_price": _to_decimal(winner["open"]),
        "direction": "UP" if winner["pct_change"] >= 0 else "DOWN",
        "raw_s3_key": winner["raw_s3_key"],
        "raw_hash": winner["raw_hash"],
        "computed_at_utc": now_utc.isoformat(),
        "error_count": len(errors),
    }

    table.put_item(Item=item)

    _log("ingest_success", winner=item, errors=errors[:3])

    return {
        "statusCode": 200,
        "body": json.dumps({"winner": item, "errors": errors}, default=_json_default),
        "headers": {"Content-Type": "application/json"},
    }