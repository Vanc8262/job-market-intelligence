"""Market filters over normalized postings."""

from __future__ import annotations

from models.job_posting import JobPosting

US_MARKET_COUNTRY = "United States"


def is_us_market(record: JobPosting) -> bool:
    """Return whether a posting is known to be in the US market.

    The country must be the canonical "United States" (the normalizer maps "US", "USA" and
    other aliases to it) and must have been stated by the source or matched in the location
    text; a country filled from ``default_country`` is a guess and does not count.
    """
    location = record.location
    return location.country == US_MARKET_COUNTRY and location.country_source in {
        "stated",
        "matched",
    }


__all__ = ["US_MARKET_COUNTRY", "is_us_market"]
