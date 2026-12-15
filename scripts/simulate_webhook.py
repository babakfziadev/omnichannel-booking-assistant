import argparse
import json
import sys
from typing import Any
from urllib import error, parse, request


def _post_json(url: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        url=url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else {}
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return exc.code, parsed
    except error.URLError as exc:
        return 0, {"error": str(exc)}


def _get_json(url: str, params: dict[str, Any] | None = None) -> tuple[int, dict[str, Any] | list[Any]]:
    full_url = f"{url}?{parse.urlencode(params)}" if params else url
    req = request.Request(url=full_url, method="GET")
    try:
        with request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else {}
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return exc.code, parsed
    except error.URLError as exc:
        return 0, {"error": str(exc)}


def _print_step(title: str, status: int, data: Any) -> None:
    print(f"\n=== {title} (HTTP {status}) ===")
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def run_simulation(base_url: str, business_slug: str, business_id: int) -> None:
    # 1. Webchat check slots
    status, data = _post_json(
        f"{base_url}/api/v1/webhooks/webchat",
        {
            "business_slug": business_slug,
            "user_id": "sim-web-1",
            "customer_name": "Ali",
            "message": "What slots are available for consultation on 2026-12-16?",
            "provider_message_id": "sim-msg-web-1",
        },
    )
    _print_step("1. Webchat - Check Slots", status, data)

    # 2. Instagram webhook (simplified payload with sender_id)
    status, data = _post_json(
        f"{base_url}/api/v1/webhooks/instagram",
        {
            "business_slug": business_slug,
            "sender_id": "sim-ig-1",
            "customer_name": "Sara",
            "message": "Salam, can I book a consultation on 2026-12-16 at 10:00?",
            "provider_message_id": "sim-msg-ig-1",
        },
    )
    _print_step("2. Instagram - Booking Request", status, data)

    # 3. WhatsApp webhook
    status, data = _post_json(
        f"{base_url}/api/v1/webhooks/whatsapp",
        {
            "business_slug": business_slug,
            "user_id": "sim-wa-1",
            "customer_name": "Mina",
            "message": "I need a human operator please.",
            "provider_message_id": "sim-msg-wa-1",
        },
    )
    _print_step("3. WhatsApp - Human Handoff", status, data)

    # 4. List bookings
    status, data = _get_json(f"{base_url}/api/v1/bookings", {"business_id": business_id})
    _print_step("4. Bookings List", status, data)

    # 5. Realtime feed
    status, data = _get_json(f"{base_url}/api/v1/realtime/feed", {"business_id": business_id})
    _print_step("5. Realtime Feed", status, data)


def main() -> int:
    parser = argparse.ArgumentParser(description="Simulate omnichannel webhooks against FastAPI server.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="API base URL")
    parser.add_argument("--business-slug", default="iran-skin-clinic", help="Target business slug")
    parser.add_argument("--business-id", type=int, default=1, help="Target business ID")
    args = parser.parse_args()

    run_simulation(
        base_url=args.base_url.rstrip("/"),
        business_slug=args.business_slug,
        business_id=args.business_id,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())