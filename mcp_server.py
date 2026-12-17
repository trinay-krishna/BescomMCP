import os
from typing import Annotated

import httpx
from fastmcp import FastMCP
from pydantic import Field

from meter_map import METER_TO_ACCOUNT

# URL of the containerized bill API (api.py), e.g. https://bescom-api.onrender.com
BILL_API_URL = os.environ.get("BILL_API_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("API_KEY")  # must match the API service's API_KEY, if set

mcp = FastMCP("bescom-bill")


def _failed(account_id: str, error: str) -> dict:
    if error == "invalid account id":
        message = (
            f"BESCOM does not recognise account ID {account_id}. "
            "Ask the user to check the number on their bill."
        )
    else:
        message = f"Could not fetch the bill for account {account_id} ({error}). Retrying may work."
    return {
        "status": "failed",
        "account_id": account_id,
        "error": error,
        "bill_amount": None,
        "message": message,
    }


async def _fetch_bill(account_id: str) -> dict:
    """Call the bill API and shape the result for the chatbot."""
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    try:
        # generous timeout: the API drives a real browser and can take a while
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{BILL_API_URL}/bill", json={"account_id": account_id}, headers=headers
            )
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPStatusError as exc:
        return _failed(account_id, f"bill API returned {exc.response.status_code}")
    except httpx.HTTPError as exc:
        return _failed(account_id, f"could not reach bill API: {exc.__class__.__name__}")

    if data.get("status") == "success":
        amount = data["bill_amount"]
        return {
            "status": "success",
            "account_id": account_id,
            "bill_amount": amount,
            "currency": "INR",
            "amount_meaning": "net amount payable on the current BESCOM bill",
            "message": (
                f"The net amount payable for BESCOM account {account_id} "
                f"is ₹{amount:,} (Indian rupees)."
            ),
        }
    return _failed(account_id, data.get("error") or "unknown error")


@mcp.tool
async def get_bill_from_accountid(
    account_id: Annotated[
        str,
        Field(
            pattern=r"^\d+$",
            description=(
                "The BESCOM account ID: digits only, e.g. 9234399. "
                "No letters, spaces, dashes or prefixes such as 'bill' or 'ID'. "
                "Pass it as a string so leading zeros are kept."
            ),
        ),
    ],
) -> dict:
    """Get the current payable electricity bill for a BESCOM (Bengaluru, India) account.

    The account ID is a plain number made only of digits (for example 9234399).
    If the user writes it with extra text like "bill9234399" or "account no. 9234399",
    pass only the digits, and tell the user you removed the extra text.
    If the user gives a METER number (starts with the letter U) use
    get_bill_from_meter_number instead.

    The amount returned is the net amount payable, in Indian rupees (INR), as an
    integer. The result includes a ready-to-read "message"; use it to answer.
    A "failed" status means no bill was fetched: "invalid account id" means BESCOM
    does not recognise that number; any other error is a technical problem and the
    user can simply retry.
    """
    return await _fetch_bill(account_id)


@mcp.tool
async def get_bill_from_meter_number(
    meter_number: Annotated[
        str,
        Field(
            pattern=r"^[Uu]?\d+$",
            description=(
                "The electricity METER number: the capital letter U followed by digits, "
                "e.g. U6928890. Pass it exactly as printed on the meter, no spaces or dashes. "
                "A few older meters have digits only (e.g. 26266589); pass those as-is. "
                "This is NOT the account ID."
            ),
        ),
    ],
) -> dict:
    """Get the current payable BESCOM bill for a customer, looked up by METER number.

    A meter number is the letter U followed by digits (for example U6928890). It is
    different from the account ID (digits only, for example 9234399). Use this tool
    when the user gives a meter number; use get_bill_from_accountid when they give
    an account ID.

    The meter number is first matched to its account ID, then the bill is fetched.
    The amount is the net amount payable, in Indian rupees (INR), as an integer.
    The result includes a ready-to-read "message"; use it to answer.
    A "failed" status with error "meter number not found" means this meter is not in
    the known list, so no bill could be fetched: ask the user to check the number or
    give the account ID instead.
    """
    meter = meter_number.strip().upper()
    account_id = METER_TO_ACCOUNT.get(meter)
    if account_id is None:
        return {
            "status": "failed",
            "meter_number": meter,
            "account_id": None,
            "error": "meter number not found",
            "bill_amount": None,
            "message": (
                f"Meter number {meter} is not in the known list of meters, so no bill "
                "could be fetched. Ask the user to double-check the meter number "
                "(it starts with the letter U followed by digits), or to give the "
                "account ID instead."
            ),
        }

    result = await _fetch_bill(account_id)
    result["meter_number"] = meter
    if result["status"] == "success":
        result["message"] = (
            f"Meter {meter} belongs to BESCOM account {account_id}. "
            f"The net amount payable is ₹{result['bill_amount']:,} (Indian rupees)."
        )
    else:
        result["message"] = f"Meter {meter} maps to account {account_id}. " + result["message"]
    return result


if __name__ == "__main__":
    # Render provides the port via the PORT env var and needs 0.0.0.0.
    mcp.run(
        transport="http",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 8001)),
    )
