"""Configuration-driven normalization for canonical job postings."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

from models.job_posting import (
    JobPosting,
    LocationInfo,
    PayPeriod,
    PositionInfo,
    SalaryInfo,
    SkillInfo,
    WorkplaceType,
)
from utils.config import AmbiguousSkillRule, Config

_SPACE_PATTERN = re.compile(r"\s+")
_SALARY_AMOUNT_PATTERN = re.compile(
    r"(?<!\w)(?:USD|CAD|GBP|EUR|US\$|C\$|\$|\u00a3|\u20ac)?\s*"
    r"(?P<amount>\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<scale>[kKmM])?"
)


_LOCATION_SEPARATORS = re.compile(r"[,;/|()\[\]\-\u2013\u2014]")


def _is_letter_code(value: str) -> bool:
    """Return whether ``value`` is a two- or three-letter country code such as US or GBR."""
    return 2 <= len(value) <= 3 and value.isascii() and value.isalpha()


class JobPostingNormalizer:
    """Normalize canonical fields using the project's YAML taxonomies."""

    def __init__(self, config: Config | None = None) -> None:
        """Initialize with the shared configuration manager."""
        self.config = config or Config()
        self._country_forms: dict[str, str] | None = None

    def normalize(self, posting: JobPosting) -> JobPosting:
        """Return a deeply copied posting with normalized canonical fields."""
        normalized = posting.model_copy(deep=True)
        normalized.position = self._normalize_position(normalized.position)
        normalized.company.normalized_name = self._normalize_company_name(normalized.company.name)
        normalized.location = self._normalize_location(normalized.location)
        normalized.salary = self._normalize_salary(normalized.salary)
        normalized.skills = self._normalize_skills(normalized)
        return normalized

    def classify_title(self, title: str) -> PositionInfo:
        """Return the family and seniority the current taxonomy gives a bare title."""
        return self._normalize_position(PositionInfo(title=title))

    def _normalize_position(self, position: PositionInfo) -> PositionInfo:
        result = position.model_copy(deep=True)
        title = self._clean_text(result.title)
        matches: list[tuple[int, str, str]] = []
        for canonical in self.config.titles.canonical_titles:
            for surface in [canonical.title, *canonical.aliases]:
                if self._contains_phrase(title, surface):
                    matches.append((len(surface), canonical.family, canonical.title))
        taxonomy = self.config.titles
        if result.family and result.family not in taxonomy.families:
            # Extractors pass the source department as a provisional family; keep it as
            # the department and classify the title into a governed family instead.
            result.department = result.department or result.family
            result.family = None
        if matches:
            _, result.family, result.normalized_title = max(matches, key=lambda item: item[0])
        else:
            result.normalized_title = title
            if result.family is None:
                result.family = next(
                    (
                        rule.family
                        for rule in taxonomy.family_rules
                        if any(self._contains_phrase(title, keyword) for keyword in rule.keywords)
                    ),
                    taxonomy.fallback_family,
                )

        seniority_keywords = self.config.titles.seniority_keywords
        seniority_matches: list[tuple[int, int, str]] = []
        for precedence, (level, keywords) in enumerate(seniority_keywords.items()):
            for keyword in self._strings(keywords):
                if self._contains_phrase(title, keyword):
                    seniority_matches.append((precedence, len(keyword), level))
        if seniority_matches:
            result.seniority = max(seniority_matches, key=lambda item: item[:2])[2]
        return result

    def _normalize_company_name(self, name: str) -> str:
        company_config = self.config.companies.model_dump()
        cleaned = self._clean_text(name)
        comparison = self._comparison_key(cleaned)
        aliases = self._mapping(company_config.get("aliases"))
        for alias, canonical in aliases.items():
            if comparison == self._comparison_key(alias):
                return self._clean_text(str(canonical))

        suffixes = sorted(
            self._strings(company_config.get("legal_suffixes")), key=len, reverse=True
        )
        normalized = cleaned
        changed = True
        while changed:
            changed = False
            for suffix in suffixes:
                pattern = rf"(?:\s*[,.-]?\s*){re.escape(suffix)}[.]?$"
                updated = re.sub(pattern, "", normalized, flags=re.IGNORECASE).strip(" ,.-")
                if updated != normalized:
                    normalized = updated
                    changed = True
                    break
        return normalized or cleaned

    def _normalize_location(self, location: LocationInfo) -> LocationInfo:
        config = self.config.locations.model_dump()
        raw = self._optional_clean_text(location.raw)
        city = self._optional_clean_text(location.city)
        region = self._optional_clean_text(location.region)
        country = self._optional_clean_text(location.country)
        workplace_type = location.workplace_type

        if raw and workplace_type == WorkplaceType.UNKNOWN:
            normalized_raw = raw.casefold()
            hybrid_keywords = self._strings(config.get("hybrid_keywords"))
            remote_keywords = self._strings(config.get("remote_keywords"))
            if any(keyword.casefold() in normalized_raw for keyword in hybrid_keywords):
                workplace_type = WorkplaceType.HYBRID
            elif any(keyword.casefold() in normalized_raw for keyword in remote_keywords):
                workplace_type = WorkplaceType.REMOTE
            else:
                workplace_type = WorkplaceType.ONSITE

        country_source = location.country_source
        if country is not None:
            country = self._canonical_country(country)
            country_source = country_source or "stated"
        elif raw:
            country = self._country_in_text(raw, config)
            country_source = "matched" if country else None

        if raw and (city is None or region is None):
            parsed_city, parsed_region, parts_country = self._parse_location_parts(raw, config)
            if parts_country is not None and country is None:
                country, country_source = parts_country, "matched"
            city = city or parsed_city
            region = region or parsed_region

        if country is None and region is not None:
            subdivision_country = self._region_country(city, region)
            if subdivision_country is not None:
                country, country_source = subdivision_country, "matched"
        if country is None and location.office_locations:
            office_country = self._office_country(location.office_locations, config)
            if office_country is not None:
                country, country_source = office_country, "matched"
        if country is None and (city or region):
            country = self._optional_clean_text(config.get("default_country"))
            country_source = "default" if country else None
        return location.model_copy(
            update={
                "raw": raw,
                "city": city,
                "region": region,
                "country": country,
                "country_source": country_source if country else None,
                "workplace_type": workplace_type,
            }
        )

    def _parse_location_parts(
        self, text: str, config: Mapping[str, Any]
    ) -> tuple[str | None, str | None, str | None]:
        """Split location text into (city, region, country named by its last part)."""
        geographic = self._remove_workplace_terms(text, config)
        parts = [part.strip() for part in geographic.split(",") if part.strip()]
        city: str | None = None
        region: str | None = None
        country: str | None = None
        if len(parts) >= 2:
            country = self._country_token(parts[-1])
            city = parts[0]
            if country is None:
                region = parts[1]
            elif len(parts) >= 3:
                region = parts[1]
        elif len(parts) == 1 and not self._only_workplace_term(parts[0], config):
            country = self._country_token(parts[0])
            if country is None:
                city = parts[0]
        return city, region, country

    def _office_country(self, offices: list[str], config: Mapping[str, Any]) -> str | None:
        """Return the one country every office text resolves to, else None."""
        countries: set[str] = set()
        for office in offices:
            text = self._optional_clean_text(office)
            if not text:
                continue
            city, region, parts_country = self._parse_location_parts(text, config)
            country = self._country_in_text(text, config) or parts_country
            if country is None and region is not None:
                country = self._region_country(city, region)
            if country is None:
                return None
            countries.add(country)
        return next(iter(countries)) if len(countries) == 1 else None

    def _country_lookup(self) -> dict[str, str]:
        """Return every configured country form (casefolded) mapped to its canonical name."""
        if self._country_forms is None:
            forms: dict[str, str] = {}
            for canonical in self._country_order():
                forms.setdefault(canonical.casefold(), canonical)
            for canonical, aliases in self.config.locations.country_aliases.items():
                for alias in aliases:
                    forms.setdefault(alias.strip().casefold(), canonical)
            self._country_forms = forms
        return self._country_forms

    def _country_order(self) -> list[str]:
        """Canonical countries in match order: default, configured regions, then aliases."""
        locations = self.config.locations
        countries: list[str] = []
        if locations.default_country:
            countries.append(self._clean_text(locations.default_country))
        for values in locations.regions.values():
            for value in values:
                self._append_unique(countries, self._clean_text(value))
        for canonical in locations.country_aliases:
            self._append_unique(countries, canonical)
        return countries

    def _canonical_country(self, value: str) -> str:
        """Canonicalize a stated country by its whole value, ignoring case."""
        return self._country_lookup().get(value.casefold(), value)

    def _country_token(self, token: str) -> str | None:
        """Return the country one location part names, or None.

        Names and dotted forms compare case-insensitively; letter codes must be the whole
        part in uppercase, and state or province codes ("CA") are never countries here.
        """
        value = token.strip(" .-()")
        if not value:
            return None
        if _is_letter_code(value):
            if not value.isupper() or self._subdivision_country(value) is not None:
                return None
            return self._country_lookup().get(value.casefold())
        return self._country_lookup().get(token.strip(" -()").casefold())

    def _country_in_text(self, raw: str, config: Mapping[str, Any]) -> str | None:
        """Find a configured country in raw location text (see LocationsConfig)."""
        text = raw
        for place in self.config.locations.non_country_places:
            text = re.sub(
                rf"(?<![A-Za-z0-9]){re.escape(place)}(?![A-Za-z0-9])", " ", text, flags=re.I
            )
        tokens = {
            self._remove_workplace_terms(part, config).strip(" .")
            for part in _LOCATION_SEPARATORS.split(text)
        }
        aliases = self.config.locations.country_aliases
        for canonical in self._country_order():
            for form in [canonical, *aliases.get(canonical, [])]:
                if _is_letter_code(form):
                    if form in tokens and self._subdivision_country(form) is None:
                        return canonical
                elif self._contains_phrase(text, form):
                    return canonical
        return None

    def _region_country(self, city: str | None, region: str) -> str | None:
        """Return the country a "City, ST" region code gives, or None when it is ambiguous.

        A code that is also a country alias ("DE", "IL") or listed in
        ``ambiguous_subdivision_codes`` ("TN") counts only when it is in
        ``subdivision_preferred`` or the pair is one of ``major_markets``.
        """
        country = self._subdivision_country(region)
        if country is None:
            return None
        locations = self.config.locations
        ambiguous = (
            region in locations.ambiguous_subdivision_codes
            or region.casefold() in self._country_lookup()
        )
        if not ambiguous or region in locations.subdivision_preferred:
            return country
        pair = f"{city}, {region}".casefold() if city else None
        markets = {self._clean_text(market).casefold() for market in locations.major_markets}
        return country if pair in markets else None

    def _subdivision_country(self, code: str) -> str | None:
        """Return the country whose state or province code ``code`` is (exact uppercase)."""
        for country, codes in self.config.locations.subdivision_codes.items():
            if code in codes:
                return country
        return None

    def _normalize_salary(self, salary: SalaryInfo) -> SalaryInfo:
        salary_config = self.config.salary.model_dump()
        normalization = self._mapping(salary_config.get("normalization"))
        minimum = salary.min_amount
        maximum = salary.max_amount
        currency = salary.currency.upper()
        period = salary.pay_period

        if salary.raw_text:
            amounts = self._salary_amounts(salary.raw_text)
            if minimum is None and amounts:
                minimum = amounts[0]
            if maximum is None and amounts:
                maximum = amounts[1] if len(amounts) > 1 else amounts[0]
            currency = self._currency_from_text(salary.raw_text, currency)
            if period == PayPeriod.UNKNOWN:
                period = self._period_from_text(salary.raw_text, period)

        # As posted: before the default period and annualizing. A second pass over an already
        # normalized salary keeps the first pass's values (normalization is idempotent).
        # The carry assumes extractors never set posted_*: any posted amount on the input is
        # taken to come from an earlier pass. A caller that copies a normalized posting with
        # a new salary must clear posted_* first, or the old posted values are kept.
        if salary.posted_min_amount is not None or salary.posted_max_amount is not None:
            posted_min, posted_max = salary.posted_min_amount, salary.posted_max_amount
            posted_period = salary.posted_pay_period
        else:
            stated = minimum is not None or maximum is not None
            posted_min, posted_max = minimum, maximum
            posted_period = period if stated and period != PayPeriod.UNKNOWN else None

        if period == PayPeriod.UNKNOWN:
            period = self._pay_period(normalization.get("default_period"))

        if minimum is not None or maximum is not None:
            if period == PayPeriod.HOURLY:
                annual_hours = self._positive_float(normalization.get("annual_hours"), 2080.0)
                minimum = minimum * annual_hours if minimum is not None else None
                maximum = maximum * annual_hours if maximum is not None else None
                period = PayPeriod.YEARLY
            elif period == PayPeriod.MONTHLY:
                minimum = minimum * 12 if minimum is not None else None
                maximum = maximum * 12 if maximum is not None else None
                period = PayPeriod.YEARLY

        return SalaryInfo(
            min_amount=minimum,
            max_amount=maximum,
            currency=currency,
            pay_period=period,
            raw_text=salary.raw_text,
            posted_min_amount=posted_min,
            posted_max_amount=posted_max,
            posted_pay_period=posted_period,
        )

    def _normalize_skills(self, posting: JobPosting) -> SkillInfo:
        categories = self.config.skills.categories
        haystack = "\n".join(
            value
            for value in (
                posting.position.title,
                posting.description.clean_text,
                posting.description.raw_text,
            )
            if value
        )
        canonical_by_key = {
            self._comparison_key(skill): skill
            for configured_skills in categories.values()
            for skill in configured_skills
        }

        explicit: list[str] = []
        for skill in posting.skills.explicit:
            cleaned = self._clean_text(skill)
            canonical = canonical_by_key.get(self._comparison_key(cleaned), cleaned)
            self._append_unique(explicit, canonical)

        inferred: list[str] = []
        for category, configured_skills in categories.items():
            for skill in configured_skills:
                if self._mentions_skill(haystack, skill, category) and not self._contains_value(
                    explicit, skill
                ):
                    self._append_unique(inferred, skill)
        for skill in posting.skills.inferred:
            cleaned = self._clean_text(skill)
            canonical = canonical_by_key.get(self._comparison_key(cleaned), cleaned)
            if not self._contains_value(explicit, canonical):
                self._append_unique(inferred, canonical)

        categorized: dict[str, list[str]] = {}
        combined = [*explicit, *inferred]
        for category, configured_skills in categories.items():
            values = [skill for skill in configured_skills if self._contains_value(combined, skill)]
            if values:
                categorized[category] = values
        return SkillInfo(explicit=explicit, inferred=inferred, categories=categorized)

    @staticmethod
    def _salary_amounts(value: str) -> list[float]:
        amounts: list[float] = []
        for match in _SALARY_AMOUNT_PATTERN.finditer(value):
            amount = float(match.group("amount").replace(",", ""))
            scale = (match.group("scale") or "").casefold()
            if scale == "k":
                amount *= 1_000
            elif scale == "m":
                amount *= 1_000_000
            amounts.append(amount)
            if len(amounts) == 2:
                break
        return amounts

    @staticmethod
    def _currency_from_text(value: str, fallback: str) -> str:
        normalized = value.upper()
        if "CAD" in normalized or "C$" in normalized:
            return "CAD"
        if "GBP" in normalized or "\u00a3" in value:
            return "GBP"
        if "EUR" in normalized or "\u20ac" in value:
            return "EUR"
        if "USD" in normalized or "$" in value:
            return "USD"
        return fallback

    @staticmethod
    def _period_from_text(value: str, fallback: PayPeriod) -> PayPeriod:
        normalized = value.casefold()
        if any(term in normalized for term in ("hour", "/hr", "hourly")):
            return PayPeriod.HOURLY
        if any(term in normalized for term in ("month", "/mo", "monthly")):
            return PayPeriod.MONTHLY
        if any(term in normalized for term in ("year", "annual", "annually")):
            return PayPeriod.YEARLY
        return fallback

    @staticmethod
    def _pay_period(value: object) -> PayPeriod:
        normalized = str(value or "").casefold()
        return next(
            (period for period in PayPeriod if period.value == normalized),
            PayPeriod.UNKNOWN,
        )

    @staticmethod
    def _positive_float(value: object, fallback: float) -> float:
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
        return fallback

    @classmethod
    def _remove_workplace_terms(cls, value: str, config: Mapping[str, Any]) -> str:
        cleaned = value
        keywords = [
            *cls._strings(config.get("remote_keywords")),
            *cls._strings(config.get("hybrid_keywords")),
        ]
        onsite = {keyword.casefold() for keyword in cls._strings(config.get("onsite_keywords"))}
        keywords.extend(onsite)
        for keyword in sorted(keywords, key=len, reverse=True):
            pattern = re.escape(keyword)
            if keyword.casefold() in onsite:
                pattern = rf"(?<!\w){pattern}(?!\w)"
            cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)
        return cleaned.strip(" ,-();/|")

    @classmethod
    def _only_workplace_term(cls, value: str, config: Mapping[str, Any]) -> bool:
        return not cls._remove_workplace_terms(value, config)

    def skills_in_text(self, text: str) -> list[str]:
        """Return taxonomy skills mentioned in ``text``, in taxonomy order.

        Uses the same alias and ambiguity rules as posting normalization, so a
        requirement line and its posting agree on which skills it names.
        """
        found: list[str] = []
        for category, configured_skills in self.config.skills.categories.items():
            for skill in configured_skills:
                if skill not in found and self._mentions_skill(text, skill, category):
                    found.append(skill)
        return found

    def _mentions_skill(self, text: str, skill: str, category: str) -> bool:
        """Return whether ``text`` mentions ``skill`` or one of its aliases.

        Short aliases (``ML``, ``JS``) must match their exact case; skills with an
        ambiguity rule (``Go``) also need technical context around the mention.
        """
        skills_config = self.config.skills
        rule = skills_config.ambiguous.get(skill)
        if rule is None:
            if self._contains_phrase(text, skill):
                return True
        elif self._ambiguous_mention(text, skill, rule, skills_config.categories[category]):
            return True
        for alias in skills_config.aliases.get(skill, []):
            exact_case = " " not in alias and len(alias) <= 4
            if self._contains_phrase(text, alias, case_sensitive=exact_case):
                return True
        return False

    @classmethod
    def _ambiguous_mention(
        cls, text: str, skill: str, rule: AmbiguousSkillRule, related: list[str]
    ) -> bool:
        flags = 0 if rule.case_sensitive else re.IGNORECASE
        # "C" must not match inside "C++", "C#", or "D.C."; likewise for other letters.
        pattern = re.compile(rf"(?<![A-Za-z0-9+#.]){re.escape(skill)}(?![A-Za-z0-9+#])", flags)
        # Single-letter neighbours ("R", "C") are too ambiguous to vouch for each other.
        context = [
            term
            for term in [*related, *rule.context_terms]
            if term != skill and (len(term) > 1 or term in rule.context_terms)
        ]
        for match in pattern.finditer(text):
            after = text[match.end() : match.end() + 12]
            if any(
                after.casefold().startswith(item.casefold()) for item in rule.reject_followed_by
            ):
                continue
            before = text[: match.start()].rstrip()
            if any(
                re.search(rf"(?<![A-Za-z0-9]){re.escape(lead)}$", before, re.IGNORECASE)
                for lead in rule.lead_in
            ):
                return True
            following = text[match.end() :].lstrip()
            if any(
                re.match(rf"{re.escape(term)}(?![A-Za-z0-9])", following, re.IGNORECASE)
                for term in rule.trailing
            ):
                return True
            window = text[
                max(0, match.start() - rule.context_window) : match.end() + rule.context_window
            ]
            if any(
                cls._contains_phrase(window, term, case_sensitive=len(term) <= 2)
                for term in context
            ):
                return True
        return False

    @staticmethod
    def _contains_phrase(value: str, phrase: str, *, case_sensitive: bool = False) -> bool:
        pattern = rf"(?<![A-Za-z0-9]){re.escape(phrase)}(?![A-Za-z0-9])"
        flags = 0 if case_sensitive else re.IGNORECASE
        return re.search(pattern, value, flags=flags) is not None

    @staticmethod
    def _comparison_key(value: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()

    @staticmethod
    def _clean_text(value: str) -> str:
        return _SPACE_PATTERN.sub(" ", value).strip()

    @classmethod
    def _optional_clean_text(cls, value: object) -> str | None:
        if value is None:
            return None
        cleaned = cls._clean_text(str(value))
        return cleaned or None

    @staticmethod
    def _mapping(value: object) -> dict[str, Any]:
        return dict(value) if isinstance(value, Mapping) else {}

    @staticmethod
    def _strings(value: object) -> list[str]:
        if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
            return []
        return [str(item).strip() for item in value if str(item).strip()]

    @staticmethod
    def _contains_value(values: Sequence[str], expected: str) -> bool:
        normalized = expected.casefold()
        return any(value.casefold() == normalized for value in values)

    @classmethod
    def _append_unique(cls, values: list[str], value: str) -> None:
        if not cls._contains_value(values, value):
            values.append(value)


__all__ = ["JobPostingNormalizer"]
