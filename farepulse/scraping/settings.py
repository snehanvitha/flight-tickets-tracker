"""Polite Scrapy configuration for publicly accessible flight pages."""

from __future__ import annotations

from farepulse.config import DATA_DIR

BOT_NAME = "farepulse"
SPIDER_MODULES = ["farepulse.scraping.spiders"]
NEWSPIDER_MODULE = "farepulse.scraping.spiders"

ROBOTSTXT_OBEY = True
USER_AGENT = "FarePulse/0.1 (+https://github.com/example/farepulse; public flight price research)"

CONCURRENT_REQUESTS = 4
CONCURRENT_REQUESTS_PER_DOMAIN = 1
DOWNLOAD_DELAY = 1.5
RANDOMIZE_DOWNLOAD_DELAY = True

AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 1.5
AUTOTHROTTLE_MAX_DELAY = 12.0

RETRY_ENABLED = True
RETRY_TIMES = 3
RETRY_HTTP_CODES = [429, 500, 502, 503, 504]
DOWNLOAD_TIMEOUT = 25

HTTPCACHE_ENABLED = True
HTTPCACHE_EXPIRATION_SECS = 4 * 3600
HTTPCACHE_DIR = str(DATA_DIR / "httpcache")
HTTPCACHE_POLICY = "scrapy.extensions.httpcache.RFC2616Policy"

ITEM_PIPELINES = {
    "farepulse.scraping.pipelines.FarePulseDuckDBPipeline": 300,
}

LOG_LEVEL = "INFO"
REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
FEED_EXPORT_ENCODING = "utf-8"
