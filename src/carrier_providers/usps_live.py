"""Opt-in USPS Domestic Prices and separate Service Standards Directory context."""

import json
import math
import re
import threading
import time
from collections import deque
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from src.carrier_adapter import QuoteResponse
from src.carrier_quotes import ESTIMATE_TYPES, GUARANTEES, Provenance, Quote, shipment_identity

HOST = "https://apis.usps.com"
TOKEN = "/oauth2/v3/token"
PRICES = "/prices/v3/total-rates/search"
DIRECTORY = "/service-standards-directory/v3/reporter"
SERVICES = {"USPS_GROUND_ADVANTAGE": "Ground Advantage", "PRIORITY_MAIL": "Priority Mail"}
FRESHNESS = timedelta(minutes=5)
ACTIVATION_FLAGS = (
    "ROUTEWISE_LIVE_QUOTES", "ROUTEWISE_USPS_ENABLED", "ROUTEWISE_USPS_AUTHORIZED_FREE_USE",
)


class ProviderError(ValueError):
    """Fixed diagnostic suitable for display."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def post(path, payload, token=None):
    if path not in (TOKEN, PRICES, DIRECTORY):
        raise ProviderError("Unsupported USPS operation.")
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(HOST + path, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with build_opener(NoRedirect()).open(request, timeout=5) as response:
            data = response.read(524_289)
        if len(data) > 524_288:
            raise ProviderError("USPS returned an oversized response.")
        body = json.loads(data, parse_float=Decimal)
        if not isinstance(body, dict):
            raise ProviderError("USPS returned an unsupported response.")
        return body
    except HTTPError as error:
        error.close()
        if error.code in (401, 403):
            raise ProviderError("USPS authorization was refused.") from None
        if error.code == 429:
            delay = error.headers.get("Retry-After", "") if error.headers else ""
            raise Throttled(delay) from None
        raise ProviderError("USPS did not return a quote for this request.") from None
    except (URLError, OSError):
        raise ProviderError("USPS could not be reached within the request limit.") from None
    except (UnicodeError, json.JSONDecodeError):
        raise ProviderError("USPS returned an unreadable response.") from None


class Throttled(ProviderError):
    def __init__(self, retry_after=""):
        super().__init__("USPS is rate limited. Try again later.")
        self.delay = 60
        if isinstance(retry_after, str) and retry_after.isascii() and retry_after.isdecimal() and len(retry_after) < 10:
            self.delay = max(60, int(retry_after))
        else:
            from email.utils import parsedate_to_datetime

            try:
                retry_at = parsedate_to_datetime(retry_after)
                if retry_at.tzinfo:
                    self.delay = max(60, (retry_at - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass


class RequestBudget:
    def __init__(self):
        self.lock = threading.Lock()
        self.calls = deque()
        self.resume_at = 0

    def take(self, limit):
        with self.lock:
            now = time.monotonic()
            while self.calls and self.calls[0] <= now - 3600:
                self.calls.popleft()
            if now < self.resume_at or len(self.calls) >= limit:
                raise ProviderError("The RouteWise USPS request limit has been reached. Try again later.")
            self.calls.append(now)

    def cool_down(self, seconds):
        with self.lock:
            self.resume_at = max(self.resume_at, time.monotonic() + seconds)


BUDGET = RequestBudget()


def request_payload(request, today):
    if (
        not all(re.fullmatch(r"[0-9]{5}", item) for item in (request.origin_zip, request.destination_zip))
        or not request.standard_parcel or request.tender != "Drop-off"
        or request.destination_type not in ("Residential", "Commercial")
        or request.pricing_tier != "Retail" or not 0 <= (request.shipping_date - today).days <= 7
    ):
        raise ProviderError("USPS retail lookup supports standard retail drop-off parcels mailing within seven days.")
    length, width, height = sorted(request.dimensions_in, reverse=True)
    weight = request.weight_lb
    if not all(math.isfinite(number) and number > 0 for number in (weight, length, width, height)):
        raise ProviderError("Enter positive packed weight and dimensions for USPS.")
    if weight > 70 or length + 2 * (width + height) > 108:
        raise ProviderError("The parcel is outside this USPS lookup's size or weight limits.")
    return {
        "originZIPCode": request.origin_zip, "destinationZIPCode": request.destination_zip,
        "weight": weight, "length": length, "width": width, "height": height,
        "mailingDate": request.shipping_date.isoformat(), "priceType": "RETAIL",
        "mailClasses": list(SERVICES), "hasNonstandardCharacteristics": False,
        "extraServices": [],
    }


def money(value):
    if type(value) not in (int, float, Decimal):
        return None
    number = Decimal(str(value))
    if not number.is_finite() or not 0 <= number <= 100_000 or number % Decimal("0.01"):
        return None
    return number


def effective(rate, day):
    try:
        start = date.fromisoformat(rate["startDate"])
        end = date.fromisoformat(rate["endDate"]) if rate.get("endDate") else date.max
        return start <= day <= end
    except (TypeError, ValueError, KeyError):
        return False


def normalize_prices(body, request, now):
    options = body.get("rateOptions")
    if not isinstance(options, list):
        raise ProviderError("USPS returned an unsupported Domestic Prices response.")
    for field, expected in (("originZIPCode", request.origin_zip), ("destinationZIPCode", request.destination_zip),
                            ("mailingDate", request.shipping_date.isoformat())):
        if field in body and body[field] != expected:
            raise ProviderError("The USPS quote did not match the requested shipment.")
    identity = shipment_identity({
        "origin_zip": request.origin_zip, "destination_zip": request.destination_zip,
        "weight": request.weight_lb, **dict(zip(("length", "width", "height"), request.dimensions_in)),
        "shipping_date": request.shipping_date, "mode": request.shipping_mode,
    })
    offers = []
    for option in options:
        if not isinstance(option, dict) or not isinstance(option.get("rates"), list):
            continue
        rates = option["rates"]
        if len(rates) != 1 or not isinstance(rates[0], dict):
            continue
        rate = rates[0]
        service = rate.get("mailClass")
        if not isinstance(service, str) or service not in SERVICES or rate.get("priceType") != "RETAIL":
            continue
        base = money(option.get("totalBasePrice"))
        postage = money(rate.get("price"))
        fees = rate.get("fees")
        fee_prices = [money(fee.get("price")) if isinstance(fee, dict) else None
                      for fee in fees] if isinstance(fees, list) else None
        explicit_total = money(option.get("totalPrice")) if "totalPrice" in option else base
        currency_matches = all(item.get("currency", "USD") == "USD" for item in (body, option, rate))
        complete = (
            currency_matches and base is not None and postage is not None
            and fee_prices is not None and all(price is not None for price in fee_prices)
            and postage + sum(fee_prices) == base == explicit_total
            and option.get("extraServices", []) == []
            and not any(item.get("warnings") for item in (body, rate, option))
            and effective(rate, request.shipping_date)
        )
        if complete:
            note = f"Included fees: USD {sum(fee_prices):.2f}"
        else:
            note = "Rate total, fees, or effective dates could not be confirmed."
        offers.append(Quote(
            carrier="USPS", service=SERVICES[service], total=base if currency_matches else None,
            complete_total=complete, shipping_date=request.shipping_date, obtained=now.date(),
            guarantee=GUARANTEES[0], terms=note, qualifications="", estimate_type=ESTIMATE_TYPES[0],
            identity=identity, package_confirmed=True, pricing_tier="Retail", tender=request.tender,
            destination_type=request.destination_type, discounts="None",
            surcharges="Included" if complete else "Unknown",
            provenance=Provenance(channel="USPS Domestic Prices API",
                                  verification="Carrier API response", reference=HOST + PRICES,
                                  retrieved_at=now, expires_at=now + FRESHNESS),
        ))
    counts = {offer.service: sum(peer.service == offer.service for peer in offers) for offer in offers}
    return tuple(
        replace(offer, complete_total=False, terms="Multiple rate options were returned for this service.")
        if counts[offer.service] > 1 else offer
        for offer in offers
    )


def enabled(settings):
    return all(settings.get(key) == "true" for key in ACTIVATION_FLAGS)


class USPSLive:
    def __init__(self, settings, *, transport=post, budget=BUDGET):
        self.settings = settings
        self.transport = transport
        self.budget = budget

    def quotes(self, request):
        settings = self.settings
        if not enabled(settings):
            return QuoteResponse(unavailable_reason="USPS live quotes are disabled.")
        try:
            limit = int(settings.get("ROUTEWISE_USPS_REQUESTS_PER_HOUR", "0"))
        except (ValueError, TypeError):
            limit = 0
        if not 3 <= limit <= 100:
            return QuoteResponse(unavailable_reason="USPS requires an approved hourly request budget.")
        client = settings.get("ROUTEWISE_USPS_CLIENT_ID")
        secret = settings.get("ROUTEWISE_USPS_CLIENT_SECRET")
        if not client or not secret:
            return QuoteResponse(unavailable_reason="USPS credentials have not been configured.")

        def send(path, payload, token=None):
            self.budget.take(limit)
            try:
                return self.transport(path, payload, token)
            except Throttled as error:
                self.budget.cool_down(error.delay)
                raise

        try:
            payload = request_payload(request, date.today())
            auth = send(TOKEN, {"grant_type": "client_credentials", "client_id": client, "client_secret": secret})
            token = auth.get("access_token")
            if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,8192}", token):
                raise ProviderError("USPS did not issue a usable access token.")
            prices = send(PRICES, payload, token)
            offers = normalize_prices(prices, request, datetime.now(timezone.utc))
        except ProviderError as error:
            return QuoteResponse(unavailable_reason=str(error))
        if not offers:
            return QuoteResponse(unavailable_reason="USPS returned no supported retail parcel offers.")

        notes, warnings = [], []
        if settings.get("ROUTEWISE_USPS_STANDARDS_ENABLED") == "true":
            try:
                notes.extend(directory_notes(send, request, token))
            except ProviderError:
                warnings.append("USPS service-standard reference information was unavailable.")
        return QuoteResponse(offers, warnings=tuple(warnings), reference_notes=tuple(notes))


def directory_notes(send, request, token):
    query = {"originZIPCode": request.origin_zip, "destinationZIPCode": request.destination_zip,
             "responseFormat": "5D_EXPANDED", "limit": 1}
    ground = request.weight_lb >= 1
    for label, mail_class, field in (
        ("Ground Advantage", "USPS_GROUND_ADVANTAGE" if ground else "USPS_GROUND_ADVANTAGE_LIGHTWEIGHT",
         "GAHSvcStd" if ground else "GALSvcStd"),
        ("Priority Mail", "PRIORITY_MAIL", "PriSvcStd"),
    ):
        body = send(DIRECTORY, query | {"mailClass": mail_class}, token)
        rows = body.get("standards")
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            continue
        row = rows[0]
        if row.get("originZIPCode") != request.origin_zip or row.get("destinationZIPCode") != request.destination_zip:
            continue
        days = row.get(field)
        try:
            start = date.fromisoformat(body["effectiveDate"])
        except (ValueError, KeyError, TypeError):
            continue
        if type(days) is int and 1 <= days <= 30 and start <= request.shipping_date:
            yield f"{label}: {days} days in the USPS directory effective {start.isoformat()}."
