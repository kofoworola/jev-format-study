"""Error responses, in the shape each provider documents for its errors."""

import random

KINDS = [
    (401, "auth"),
    (403, "forbidden"),
    (429, "rate"),
    (500, "server"),
]
WORDS = {
    "auth": "The access token is invalid or has expired.",
    "forbidden": "The connected account doesn't have access to this resource.",
    "rate": "Too many requests. Try again later.",
    "server": "An unexpected error occurred.",
}


def error_response(app: str, rng: random.Random):
    code, kind = rng.choice(KINDS)
    text = WORDS[kind]
    match app:
        case "google_calendar":
            reason = {
                "auth": "authError",
                "forbidden": "forbidden",
                "rate": "rateLimitExceeded",
                "server": "backendError",
            }[kind]
            return {
                "error": {
                    "code": code,
                    "message": text,
                    "errors": [{"domain": "global", "reason": reason, "message": text}],
                }
            }
        case "calendly":
            title = {
                "auth": "Unauthenticated",
                "forbidden": "Permission Denied",
                "rate": "Too Many Requests",
                "server": "Internal Server Error",
            }[kind]
            return {"title": title, "message": text}
        case "calcom":
            return {
                "status": "error",
                "timestamp": "",
                "path": "/v2",
                "error": {"code": kind.upper(), "message": text},
            }
        case "stripe":
            types = {
                "auth": "invalid_request_error",
                "forbidden": "invalid_request_error",
                "rate": "rate_limit_error",
                "server": "api_error",
            }
            return {"error": {"type": types[kind], "message": text}}
        case "shopify":
            return {
                "errors": [
                    {
                        "message": text,
                        "extensions": {
                            "code": {"rate": "THROTTLED", "server": "INTERNAL_SERVER_ERROR"}.get(
                                kind, "ACCESS_DENIED"
                            )
                        },
                    }
                ]
            }
        case "paddle":
            return {
                "error": {
                    "type": "api_error" if kind == "server" else "request_error",
                    "code": kind,
                    "detail": text,
                    "documentation_url": f"https://developer.paddle.com/errors/shared/{kind}",
                },
                "meta": {"request_id": f"{rng.getrandbits(64):016x}"},
            }
        case "hubspot":
            return {
                "status": "error",
                "message": text,
                "correlationId": f"{rng.getrandbits(64):016x}",
                "category": {"rate": "RATE_LIMITS", "server": "INTERNAL_ERROR"}.get(
                    kind, "MISSING_SCOPES"
                ),
            }
        case "zendesk":
            return {"error": {"title": kind.capitalize(), "message": text}}
        case "intercom":
            return {
                "type": "error.list",
                "request_id": f"{rng.getrandbits(48):012x}",
                "errors": [{"code": kind, "message": text}],
            }
        case "github":
            return {
                "message": text,
                "documentation_url": "https://docs.github.com/rest",
                "status": str(code),
            }
    raise KeyError(app)
