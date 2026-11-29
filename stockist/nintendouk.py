import json
import logging
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from stockist.stockist import Stock, Stockist

log = logging.getLogger(__name__)

# Availability types reported by the Nintendo UK API, mapped to a stock status
# and embed colour. Anything not listed here is treated as out of stock.
_AVAILABILITY: dict[str, tuple[Stock, int]] = {
    "InStock": (Stock.IN_STOCK, 0x00FF00),
    "PreOrder": (Stock.PRE_ORDER, 0xFFA500),
    "OutOfStock": (Stock.OUT_OF_STOCK, 0xFF0000),
}


_UK_TZ = ZoneInfo("Europe/London")


def _format_release_date(value: Any) -> str | None:
    """Format a "YYYY-MM-DD" release date, or None unless it is today or later."""
    if not isinstance(value, str):
        return None
    try:
        release = date.fromisoformat(value.strip())
    except ValueError:
        return None
    # Nintendo UK is a UK store, so "today" is the date in London.
    if release < datetime.now(_UK_TZ).date():
        return None
    return f"{release.day} {release.strftime('%b %Y')}"


class NintendoUK(Stockist):
    def __init__(self, messengers: list[str]) -> None:
        super().__init__(messengers=messengers)

        self.params: dict[str, Any] = {
            "checkAvailability": "true",
            "limit": 24,
            "sort": "newest-products",
            "refine": '["cgid=amiibo"]',
            "offset": 0,
        }

    base_url: str = "https://store.nintendo.co.uk/api/catalog/products"
    name: str = "Nintendo UK"

    def _end_or_fail(self, reason: str) -> None:
        """Raise if a page after the first failed, so a partial listing is not saved.

        A failed first page just ends the run with nothing found, as before.
        """
        offset = self.params["offset"]
        if offset > 0:
            raise RuntimeError(
                f"{self.name}: page at offset {offset} failed ({reason}), "
                "discarding the partial listing"
            )

    def get_amiibo(self) -> list[dict[str, Any]]:
        all_found: list[dict[str, Any]] = []
        complete = False
        self.params["offset"] = 0

        while not complete:
            response = self.scrape(url=self.base_url, payload=self.params)

            if not response.content:
                log.error(f"{self.name}: request failed or returned nothing")
                self._end_or_fail("request failed or returned nothing")
                break

            cards: Any
            try:
                cards = json.loads(response.content.decode("utf-8"))
            except json.JSONDecodeError as exc:
                log.error(
                    f"Invalid JSON: {exc.msg}, line {exc.lineno}, column {exc.colno}"
                )
                self._end_or_fail(f"invalid JSON ({exc.msg})")
                break
            except AttributeError as e:
                log.error(f"Invalid attribute: {e}")
                self._end_or_fail(f"invalid response ({e})")
                break

            if not cards:
                self._end_or_fail("empty response")
                break

            if not isinstance(cards, dict) or "data" not in cards:
                # Without this the same page would be requested forever.
                log.warning("Unexpected response from API: no data key")
                self._end_or_fail("unexpected response, no data key")
                break
            log.debug("%s", cards["data"])
            if cards["data"] is None:
                log.warning("No data returned from API")
                self._end_or_fail("no data returned")
                break
            data = cards["data"]
            if not isinstance(data, dict) or "products" not in data:
                log.warning("Unexpected response from API: no products key")
                self._end_or_fail("unexpected response, no products key")
                break

            log.debug("%s", data["products"])
            if len(data["products"]) == 0:
                complete = True
            for card in data["products"]:
                name = card["name"]
                price_value = card["pricePerUnit"]
                # Convert float price to string with currency symbol
                price = (
                    f"£{price_value:.2f}"
                    if isinstance(price_value, (int, float))
                    else str(price_value)
                )
                img = card["c_productImages"][0]
                url = card["path"]
                stock = card["c_availabilityModel"]["type"]

                found: dict[str, Any] = {
                    "Colour": 0x0000FF,
                    "Title": name,
                    "Image": f"https://assets.nintendo.eu/image/upload/v1654696477/{img}",
                    "URL": f"https://store.nintendo.co.uk{url}",
                    "Price": price,
                    "Stock": "",
                    "Website": self.name,
                }

                if stock in _AVAILABILITY:
                    status, colour = _AVAILABILITY[stock]
                else:
                    log.warning(
                        f"Unknown availability type {stock!r} for "
                        f"{name}; treating as out of stock"
                    )
                    status, colour = _AVAILABILITY["OutOfStock"]
                found["Colour"] = colour
                found["Stock"] = status.value

                release = _format_release_date(card.get("c_releaseDate"))
                if release is not None:
                    found["Release"] = release

                if found not in all_found:
                    all_found.append(found)
            self.params["offset"] += 24
            if self.params["offset"] > 500:
                break
        return all_found
