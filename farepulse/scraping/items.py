"""Scrapy Item schema for normalized public flight offers."""

from __future__ import annotations

import scrapy


class FlightOfferItem(scrapy.Item):
    origin = scrapy.Field()
    destination = scrapy.Field()
    departure_date = scrapy.Field()
    departure_time = scrapy.Field()
    arrival_time = scrapy.Field()
    airline = scrapy.Field()
    flight_number = scrapy.Field()
    cabin_class = scrapy.Field()
    stops = scrapy.Field()
    stop_cities = scrapy.Field()
    duration_minutes = scrapy.Field()
    price_original = scrapy.Field()
    currency_original = scrapy.Field()
    distance_km = scrapy.Field()
    baggage_included = scrapy.Field()
    refundable = scrapy.Field()
    seats_remaining = scrapy.Field()
    booking_url = scrapy.Field()
    data_source = scrapy.Field()
    metadata = scrapy.Field()
