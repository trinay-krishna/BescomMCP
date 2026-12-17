import os

import httpx
from fastmcp import FastMCP

# URL of the containerized bill API (api.py), e.g. https://bescom-api.onrender.com
BILL_API_URL = os.environ.get("BILL_API_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("API_KEY")  # must match the API service's API_KEY, if set

mcp = FastMCP("bescom-bill")


def _failed(message: str) -> dict:
    return {"status": "failed", "error": message, "bill_amount": None}


@mcp.tool
async def get_bill_from_accountid(account_id: str) -> dict:
    """Get the current BESCOM electricity bill amount for an account id.

    Returns {"status": "success" | "failed", "error": str | None,
    "bill_amount": int | None}.
    """
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    try:
        # generous timeout: the API drives a real browser and can take a while
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{BILL_API_URL}/bill", json={"account_id": account_id}, headers=headers
            )
        resp.raise_for_status()
        return resp.json()
    except httpx.HTTPStatusError as exc:
        return _failed(f"bill API returned {exc.response.status_code}")
    except httpx.HTTPError as exc:
        return _failed(f"could not reach bill API: {exc.__class__.__name__}")


if __name__ == "__main__":
    # Render provides the port via the PORT env var and needs 0.0.0.0.
    mcp.run(
        transport="http",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8001)),
    )
