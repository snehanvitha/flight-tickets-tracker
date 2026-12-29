"""Scrapy spider parsing public HTML fare tables and Schema.org Flight JSON-LD."""

from __future__ import annotations

from typing import Any, Iterator

import scrapy

from farepulse.config import DEFAULT_ROUTES_PATH, load_routes_config
from farepulse.scraping.items import FlightOfferItem
from farepulse.scraping.parsers import parse_public_flight_page


class PublicFaresSpider(scrapy.Spider):
    """Crawls configured public HTML/JSON-LD flight pages politely."""

    name = "public_fares"

    def __init__(
        self,
        routes_path: str = str(DEFAULT_ROUTES_PATH),
        url: str | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        if url:
            self.start_urls = [url]
        else:
            _, _, targets, _ = load_routes_config(routes_path)
            self.start_urls = [t.url for t in targets if t.enabled]

    def parse(self, response: scrapy.http.Response) -> Iterator[FlightOfferItem]:
        parsed = parse_public_flight_page(response.text, source_url=response.url)
        self.logger.info("Parsed %d flight offer(s) from %s", len(parsed), response.url)
        for row in parsed:
            yield FlightOfferItem(**row)
