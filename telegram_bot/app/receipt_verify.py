"""Check a payment receipt with the bank that issued it.

The QR on a receipt only gives a reference or link. This module opens the official
receipt from the bank (Telebirr, CBE or Bank of Abyssinia), reads who received the
money and how much, and checks both against our official accounts and the fee.

Anything we can't confirm is NOT verified: the user is sent to support instead.
"""

from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any, Optional

import httpx

from .constants import CONNECTION_FEE_ETB, OFFICIAL_PAYMENT_ACCOUNTS
from .receipt_qr import ReceiptQrData

logger = logging.getLogger(__name__)

TELEBIRR_RECEIPT_URL = "https://transactioninfo.ethiotelecom.et/receipt/{ref}"
BOA_RECEIPT_URL = "https://cs.bankofabyssinia.com/api/onlineSlip/getDetails/?id={ref}"
CBE_RECEIPT_URL = "https://apps.cbe.com.et:100/?id={ref}"
# Newer CBE mobile-banking receipts (QR link https://mbreciept.cbe.com.et/v2-...).
# The receipt page itself loads its data from this public endpoint with these headers.
CBE_MB_DETAIL_URL = "https://mb.cbe.com.et/api/v1/transactions/public/transaction-detail/{token}"
CBE_MB_HEADERS = {
    "X-App-ID": "d1292e42-7400-49de-a2d3-9731caa4c819",
    "X-App-Version": "0a01980b-9859-1369-8198-59f403820000",
}

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ReceiptCheck/1.0)"}


@dataclass(frozen=True)
class ReceiptDetails:
    source: str  # which bank's receipt service answered
    reference: str
    receiver_account: str
    amount: Optional[float]
    receiver_name: str = ""
    status: str = ""
    # Bank holding the receiving account, when the receipt says it's a transfer to
    # another bank ("" = same bank as ``source``, None = another bank, name unknown).
    receiver_bank: Optional[str] = ""
    # Old CBE PDF receipts always show 4 stars (1****7717) however many digits are hidden.
    fixed_mask: bool = False
    # Payment date exactly as the receipt shows it ("" if the receipt has none).
    paid_on: str = ""


@dataclass(frozen=True)
class VerificationResult:
    verified: bool
    reason: str
    details: Optional[ReceiptDetails] = None
    account: Optional[dict[str, str]] = None


class ReceiptNotFound(Exception):
    """The bank says this reference doesn't exist."""


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------


def _account_variants(expected: str) -> set[str]:
    digits = re.sub(r"\D", "", expected)
    variants = {digits}
    # Telebirr numbers appear as 0901779055, 901779055 or 251901779055.
    if len(digits) == 10 and digits.startswith("0"):
        variants |= {digits[1:], "251" + digits[1:]}
    return variants


def account_matches(shown: str, expected: str, *, exact_length: bool = True) -> bool:
    """True if a (possibly masked) account on a receipt is the expected account.

    Receipts often hide digits, e.g. ``1****7717`` or ``2519****9055``. Every digit
    that is shown must match, at least 4 digits must be shown, and each ``*`` stands for
    exactly one digit, so the account has the right length.
    """
    cleaned = re.sub(r"[xX•]", "*", shown or "")
    cleaned = re.sub(r"[^0-9*]", "", cleaned)
    if sum(ch.isdigit() for ch in cleaned) < 4:
        return False
    pattern = "".join(
        (rf"\d{{{len(tok)}}}" if exact_length else r"\d+") if tok.startswith("*") else re.escape(tok)
        for tok in re.split(r"(\*+)", cleaned)
        if tok
    )
    return any(re.fullmatch(pattern, v) for v in _account_variants(expected))


# Words that identify each official account's bank in a receipt's bank name.
_ACCOUNT_BANK_WORDS = {
    "telebirr": ("telebirr", "ethio telecom", "ethiotelecom"),
    "cbe": ("commercial bank", "cbe"),
    "boa": ("abyssinia", "boa"),
}


def _bank_is(account: dict[str, str], bank_name: str) -> bool:
    name = (bank_name or "").lower()
    return any(word in name for word in _ACCOUNT_BANK_WORDS.get(account.get("id", ""), ()))


def match_official_account(
    shown: str, bank: Optional[str] = None, *, exact_length: bool = True
) -> Optional[dict[str, str]]:
    """The official account a receipt paid into, or None.

    ``bank`` is the receiving account's bank. A receipt only counts for an account at
    that same bank, so a Telebirr number ending 7717 can't pass for the CBE account.
    """
    for acc in OFFICIAL_PAYMENT_ACCOUNTS:
        if bank is not None and not _bank_is(acc, bank):
            continue
        if account_matches(shown, acc["accountNumber"], exact_length=exact_length):
            return acc
    return None


def _receiving_bank(details: "ReceiptDetails") -> Optional[str]:
    if details.receiver_bank == "":
        return details.source  # paid within the same bank
    return details.receiver_bank  # another bank (None = name not given)


def parse_amount(text: str) -> Optional[float]:
    match = re.search(r"(\d[\d,]*(?:\.\d+)?)", text or "")
    if not match:
        return None
    try:
        return float(match.group(1).replace(",", ""))
    except ValueError:
        return None


# A receipt must be recent: an old payment to our account (for something else, or
# someone else's) can't be reused to unlock a new connection.
MAX_RECEIPT_AGE = timedelta(days=3)
_ETHIOPIA_TZ = timezone(timedelta(hours=3))
_ISO_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_NUM_DATE = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)")
_TIME = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp][Mm])?")


def receipt_dates(text: str) -> list[datetime]:
    """Every date a receipt's date text could mean (day/month order differs by bank).

    Returns [] when no date can be read. Times without a zone are Ethiopian time.
    """
    raw = str(text or "").strip()
    if not raw:
        return []
    if raw.isdigit() and len(raw) >= 10:  # epoch seconds or milliseconds
        value = int(raw)
        try:
            return [datetime.fromtimestamp(value / 1000 if value > 10**11 else value, tz=timezone.utc)]
        except (OverflowError, OSError, ValueError):
            return []
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return [parsed if parsed.tzinfo else parsed.replace(tzinfo=_ETHIOPIA_TZ)]
    except ValueError:
        pass

    hour = minute = second = 0
    time_match = _TIME.search(raw)
    if time_match:
        hour, minute = int(time_match.group(1)), int(time_match.group(2))
        second = int(time_match.group(3) or 0)
        ampm = (time_match.group(4) or "").lower()
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0

    candidates: list[tuple[int, int, int]] = []
    iso = _ISO_DATE.search(raw)
    if iso:
        candidates.append((int(iso.group(1)), int(iso.group(2)), int(iso.group(3))))
    else:
        num = _NUM_DATE.search(raw)
        if num:
            a, b, year = int(num.group(1)), int(num.group(2)), int(num.group(3))
            if len(num.group(3)) == 2:
                candidates.append((2000 + a, b, year))  # year first (yy/mm/dd)
                year += 2000
            candidates.append((year, b, a))  # day first
            candidates.append((year, a, b))  # month first
    found: list[datetime] = []
    for year, month, day in candidates:
        try:
            when = datetime(year, month, day, hour % 24, minute, second, tzinfo=_ETHIOPIA_TZ)
        except ValueError:
            continue
        if when not in found:
            found.append(when)
    return found


def receipt_too_old(paid_on: str, now: Optional[datetime] = None) -> bool:
    """True only when every possible reading of the date is outside the allowed window.

    A date we can't read never blocks a payment (the reference can still only be used once).
    """
    dates = receipt_dates(paid_on)
    if not dates:
        return False
    now = now or datetime.now(timezone.utc)
    return not any(now - MAX_RECEIPT_AGE <= when <= now + timedelta(days=1) for when in dates)


def check_details(
    details: ReceiptDetails,
    now: Optional[datetime] = None,
    *,
    expected_amount: Optional[float] = None,
) -> VerificationResult:
    """Check receiver account and amount against our accounts and the fee.

    ``expected_amount``: the exact amount this payment must be (default: the connection fee;
    coin top-ups pass their package price).
    """
    fee = CONNECTION_FEE_ETB if expected_amount is None else float(expected_amount)
    if receipt_too_old(details.paid_on, now):
        return VerificationResult(
            False,
            f"This receipt is from {details.paid_on}. Only payments made in the last "
            f"{MAX_RECEIPT_AGE.days} days can be used.",
            details,
        )
    if details.status and not re.search(r"complet|success", details.status, re.IGNORECASE):
        return VerificationResult(False, f"The bank shows this payment as “{details.status}”, not completed.", details)
    bank = _receiving_bank(details)
    account = (
        match_official_account(details.receiver_account, bank, exact_length=not details.fixed_mask)
        if bank is not None
        else None
    )
    if account is None and bank is None:
        # Transfer to another bank whose name the receipt doesn't give: it can't be an
        # account at the paying bank itself.
        account = next(
            (
                acc
                for acc in OFFICIAL_PAYMENT_ACCOUNTS
                if not _bank_is(acc, details.source) and account_matches(details.receiver_account, acc["accountNumber"])
            ),
            None,
        )
    if account is None:
        return VerificationResult(
            False,
            "The money was not sent to one of our official accounts.",
            details,
        )
    if details.amount is None:
        return VerificationResult(False, "The amount on this receipt couldn't be read.", details, account)
    if abs(details.amount - fee) > 0.005:
        return VerificationResult(
            False,
            f"The amount paid is {details.amount:.2f} ETB, but the fee is exactly {fee:.0f} ETB.",
            details,
            account,
        )
    return VerificationResult(True, "Payment verified.", details, account)


# ---------------------------------------------------------------------------
# Bank receipt readers
# ---------------------------------------------------------------------------


class _TableParser(HTMLParser):
    """Collect every table row as a list of cell texts."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: Optional[list[str]] = None
        self._cell: Optional[list[str]] = None

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if any(self._row):
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _table_value(rows: list[list[str]], labels: tuple[str, ...]) -> str:
    """Find a labelled value: the next cell in the row, or the cell below the label."""
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            low = cell.lower()
            if not any(label in low for label in labels):
                continue
            for value in row[c + 1:]:
                if value.strip():
                    return value.strip()
            if r + 1 < len(rows) and c < len(rows[r + 1]) and rows[r + 1][c].strip():
                return rows[r + 1][c].strip()
    return ""


def _table_date(rows: list[list[str]], labels: tuple[str, ...]) -> str:
    """A labelled date: the cell below the label or the next cell, whichever is a date."""
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if not any(label in cell.lower() for label in labels):
                continue
            options = []
            if r + 1 < len(rows) and c < len(rows[r + 1]):
                options.append(rows[r + 1][c])
            options.extend(row[c + 1:])
            for value in options:
                if receipt_dates(value):
                    return value.strip()
    return ""


def parse_telebirr_html(html: str, reference: str) -> ReceiptDetails:
    if "request is not correct" in html.lower():
        raise ReceiptNotFound(reference)
    parser = _TableParser()
    parser.feed(html)
    rows = parser.rows
    receiver = _table_value(rows, ("credited party account no", "credited party account"))
    amount = _table_value(rows, ("settled amount",))
    if not receiver and not amount:
        raise ReceiptNotFound(reference)
    return ReceiptDetails(
        source="Telebirr",
        reference=reference,
        receiver_account=receiver,
        amount=parse_amount(amount),
        receiver_name=_table_value(rows, ("credited party name",)),
        status=_table_value(rows, ("transaction status",)),
        paid_on=_table_date(rows, ("payment date",)),
    )


def parse_boa_json(data: dict[str, Any], reference: str) -> ReceiptDetails:
    body = data.get("body") or []
    item = body[0] if body and isinstance(body[0], dict) else {}
    if not item or "invalid" in str(item.get("Payer's Name", "")).lower():
        raise ReceiptNotFound(reference)

    def pick(*keys: str) -> str:
        for key in keys:
            if item.get(key):
                return str(item[key])
        return ""

    return ReceiptDetails(
        source="Bank of Abyssinia",
        reference=reference,
        receiver_account=pick("Receiver's Account", "Receiver Account"),
        amount=parse_amount(pick("Transferred Amount", "Transferred amount", "Total Amount")),
        receiver_name=pick("Receiver's Name"),
        paid_on=pick("Transaction Date", "Transaction date", "Date"),
    )


def parse_cbe_mb_json(data: dict[str, Any], token: str) -> ReceiptDetails:
    """CBE mobile-banking receipt data. Transfers to another bank show the external account."""
    if not isinstance(data, dict) or not data.get("id"):
        raise ReceiptNotFound(token)
    receiver_bank: Optional[str] = ""
    if data.get("isOtherBank") and data.get("externalAccountNumber"):
        receiver = str(data.get("externalAccountNumber"))
        receiver_name = str(data.get("externalBankAccountHolderName") or "")
        receiver_bank = str(data.get("externalBankName") or data.get("beneficiaryBankName") or "") or None
    else:
        receiver = str(data.get("creditAccountNo") or "")
        receiver_name = str(data.get("creditAccountHolder") or "")
    amount = data.get("amountCredited") or data.get("debitAmount") or data.get("amountDebited")
    return ReceiptDetails(
        source="Commercial Bank of Ethiopia",
        # The FT id is the real transaction id; the link token changes between shares.
        reference=str(data["id"]),
        receiver_account=receiver,
        amount=parse_amount(str(amount or "")),
        receiver_name=receiver_name,
        status=str(data.get("status") or ""),
        receiver_bank=receiver_bank,
        paid_on=str(
            data.get("transactionDate") or data.get("transactionTime") or data.get("valueDate")
            or data.get("createdAt") or data.get("date") or ""
        ),
    )


def parse_cbe_text(text: str, reference: str) -> ReceiptDetails:
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    def value_after(start: int, label: str) -> tuple[str, int]:
        for i in range(start, len(lines)):
            if lines[i].lower().startswith(label.lower()):
                rest = lines[i][len(label):].strip(" :")
                if rest:
                    return rest, i
                if i + 1 < len(lines):
                    return lines[i + 1], i + 1
        return "", -1

    receiver_name, r_idx = value_after(0, "Receiver")
    receiver_account = ""
    if r_idx >= 0:
        receiver_account, _ = value_after(r_idx, "Account")
    amount, _ = value_after(0, "Transferred Amount")
    paid_on = ""
    for i, line in enumerate(lines):
        if line.lower().startswith("payment date"):
            for candidate in (line[len("payment date"):], *lines[i + 1:i + 2]):
                candidate = re.sub(r"^\s*(&\s*time)?\s*:?\s*", "", candidate, flags=re.IGNORECASE)
                if receipt_dates(candidate):
                    paid_on = candidate.strip()
                    break
            break
    if not receiver_account and not amount:
        raise ReceiptNotFound(reference)
    return ReceiptDetails(
        source="Commercial Bank of Ethiopia",
        reference=reference,
        receiver_account=receiver_account,
        amount=parse_amount(amount),
        receiver_name=receiver_name,
        fixed_mask=True,
        paid_on=paid_on,
    )


async def _fetch_telebirr(client: httpx.AsyncClient, ref: str) -> ReceiptDetails:
    resp = await client.get(TELEBIRR_RECEIPT_URL.format(ref=ref))
    resp.raise_for_status()
    return parse_telebirr_html(resp.text, ref)


async def _fetch_boa(client: httpx.AsyncClient, ref: str) -> ReceiptDetails:
    resp = await client.get(BOA_RECEIPT_URL.format(ref=ref))
    resp.raise_for_status()
    return parse_boa_json(resp.json(), ref)


async def _fetch_cbe(client: httpx.AsyncClient, cbe_id: str, ref: str) -> ReceiptDetails:
    resp = await client.get(CBE_RECEIPT_URL.format(ref=cbe_id))
    if resp.status_code == 404 or "pdf" not in resp.headers.get("content-type", "").lower():
        raise ReceiptNotFound(ref)
    resp.raise_for_status()
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(resp.content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    return parse_cbe_text(text, ref)


async def _fetch_cbe_mb(client: httpx.AsyncClient, token: str) -> ReceiptDetails:
    resp = await client.get(CBE_MB_DETAIL_URL.format(token=token), headers=CBE_MB_HEADERS)
    if resp.status_code in (400, 404):
        raise ReceiptNotFound(token)
    resp.raise_for_status()
    return parse_cbe_mb_json(resp.json(), token)


def _cbe_mb_token(url: Optional[str]) -> Optional[str]:
    match = re.match(r"https?://mbreciept\.cbe\.com\.et/([A-Za-z0-9_-]+)", url or "", re.IGNORECASE)
    return match.group(1) if match else None


def _cbe_id_from_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    match = re.search(r"[?&]id=([A-Za-z0-9]+)", url)
    return match.group(1) if match else None


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def verify_receipt(
    receipt: Optional[ReceiptQrData] = None,
    typed_reference: Optional[str] = None,
    *,
    client: Optional[httpx.AsyncClient] = None,
    expected_amount: Optional[float] = None,
) -> VerificationResult:
    """Open the official receipt and check the receiver account and amount."""
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=20.0, headers=_HEADERS, follow_redirects=True)
    try:
        attempts = _plan_lookups(receipt, typed_reference)
        if not attempts:
            return VerificationResult(
                False,
                "Receipts from this bank can't be checked automatically. "
                "Pay to one of the listed accounts using Telebirr, CBE or Bank of Abyssinia.",
            )
        reached_bank = False
        for name, lookup in attempts:
            try:
                details = await lookup(client)
            except ReceiptNotFound:
                reached_bank = True
                continue
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("Receipt lookup via %s failed: %s", name, exc)
                continue
            return check_details(details, expected_amount=expected_amount)
        if reached_bank:
            return VerificationResult(False, "The bank couldn't find a payment with this reference.")
        return VerificationResult(False, "We couldn't reach the bank to check this receipt right now.")
    finally:
        if own_client:
            await client.aclose()


def _plan_lookups(receipt: Optional[ReceiptQrData], typed_reference: Optional[str]):
    if receipt is not None:
        ref = receipt.reference
        bank = receipt.bank.lower()
        if "telebirr" in bank:
            return [("telebirr", lambda c: _fetch_telebirr(c, ref))]
        if "abyssinia" in bank:
            return [("boa", lambda c: _fetch_boa(c, ref))]
        if "commercial bank" in bank:
            mb_token = _cbe_mb_token(receipt.url)
            if mb_token:
                return [("cbe-mb", lambda c: _fetch_cbe_mb(c, mb_token))]
            cbe_id = _cbe_id_from_url(receipt.url) or ref
            return [("cbe", lambda c: _fetch_cbe(c, cbe_id, ref))]
        if bank == "bank transfer":
            typed_reference = ref
        else:
            return []
    if typed_reference:
        ref = typed_reference
        return [
            ("telebirr", lambda c: _fetch_telebirr(c, ref)),
            ("boa", lambda c: _fetch_boa(c, ref)),
        ]
    return []
