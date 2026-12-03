"""Configuration-driven construction of source-specific extractors."""

from __future__ import annotations

from collections.abc import Iterable

import httpx

from extractors.ashby import AshbyExtractor
from extractors.base_extractor import BaseExtractor, http_status
from extractors.greenhouse import GreenhouseExtractor
from extractors.lever import LeverExtractor
from extractors.nextera import NextEraExtractor
from extractors.phenom import PhenomExtractor
from extractors.workday import WorkdayExtractor
from storage.base import BaseStorage
from storage.bronze import BronzeStorage
from utils.checkpoint import CheckpointManager
from utils.config import (
    WATCHLIST_COHORT,
    AshbyTarget,
    CandidateQueryConfig,
    Config,
    ExtractorTarget,
    ExtractorTargetsConfig,
    GreenhouseTarget,
    LeverTarget,
    NextEraTarget,
    PhenomTarget,
    SourceAccessPolicy,
    SourcesConfig,
    WatchlistConfig,
    WorkdayTarget,
    watchlist_label,
)
from utils.logger import log_event


class ExtractorRegistryError(ValueError):
    """Raised when a configured extractor target cannot be constructed."""


def bronze_route(target: ExtractorTarget) -> tuple[str, ...]:
    """Return the board identity a target's Bronze files live under (source + board keys).

    Two targets with the same route would read and write the same Bronze folders, so this is
    the identity used both to route Bronze files in processing and to merge the watchlist.
    """
    if isinstance(target, GreenhouseTarget):
        return (target.source, target.board_token.casefold())
    if isinstance(target, LeverTarget):
        return (target.source, target.site.casefold())
    if isinstance(target, AshbyTarget):
        return (target.source, target.job_board_name.casefold())
    if isinstance(target, WorkdayTarget):
        return (target.source, target.tenant.casefold(), target.site.casefold())
    if isinstance(target, NextEraTarget | PhenomTarget):
        return (target.source, target.site.casefold())
    raise ExtractorRegistryError(f"Unsupported extractor source: {target.source}")


class ExtractorRegistry:
    """Instantiate extractor plugins from validated company target configuration."""

    def __init__(
        self,
        *,
        config: Config | None = None,
        targets: ExtractorTargetsConfig | None = None,
        watchlist: WatchlistConfig | None = None,
        source_config: SourcesConfig | None = None,
        bronze_storage: BaseStorage | None = None,
        checkpoint_manager: CheckpointManager | None = None,
    ) -> None:
        """Initialize shared extractor dependencies and the target catalog.

        Watchlist targets (default: ``Config.watchlist_targets``, empty unless jmip-data holds
        ``config/watchlist.yaml``) are merged after the public ones: an entry on a public
        target's Bronze route marks that target as watchlisted and keeps its cohort, so the
        board is collected once; any other entry becomes its own ``watchlist`` cohort target.
        The watchlist's queries (``watchlist_queries``) run only on watchlist-only targets.
        """
        self.config = config or Config()
        public = targets or self.config.extractor_targets
        watchlist_config = watchlist if watchlist is not None else self.config.watchlist_targets
        self._watchlisted: set[str] = set()
        self.targets = self._merge_watchlist(public, watchlist_config)
        self.watchlist_queries: list[CandidateQueryConfig] = list(watchlist_config.queries)
        self._watchlist_query_names = {query.name.casefold() for query in self.watchlist_queries}
        self.source_config = source_config or self.config.sources
        self.bronze_storage = bronze_storage or BronzeStorage(self.config.settings.paths.bronze_dir)
        self.checkpoint_manager = checkpoint_manager or CheckpointManager(
            self.config.settings.paths.checkpoint_dir
        )
        self._targets_by_name = {target.name.casefold(): target for target in self.targets.targets}
        self._validate_source_references(self.targets.targets)

    def _merge_watchlist(
        self, public: ExtractorTargetsConfig, watchlist: WatchlistConfig
    ) -> ExtractorTargetsConfig:
        if not watchlist.targets:
            return public
        merged: list[ExtractorTarget] = list(public.targets)
        by_route = {bronze_route(target): target.name for target in merged}
        names = {target.name.casefold() for target in merged}
        for index, entry in enumerate(watchlist.targets):
            route = bronze_route(entry)
            existing = by_route.get(route)
            if existing is not None:
                self._watchlisted.add(existing.casefold())
                continue
            if entry.name.casefold() in names:
                # Name neither the entry nor the public target: either would tell a public log
                # which employer is watched.
                raise ExtractorRegistryError(
                    f"Watchlist entry {index} reuses an existing target name on another board"
                )
            merged.append(entry)
            names.add(entry.name.casefold())
            by_route[route] = entry.name
            self._watchlisted.add(entry.name.casefold())
        return ExtractorTargetsConfig.model_construct(targets=merged)

    def cohort_for(self, target_name: str) -> str:
        """Return a target's cohort (``watchlist`` for a watchlist-only target)."""
        return self._target(target_name).cohort

    def is_watchlist_only(self, target_name: str) -> bool:
        """Return whether a target exists only because the private watchlist lists it."""
        return self._target(target_name).cohort == WATCHLIST_COHORT

    def is_local(self, target_name: str) -> bool:
        """Return whether only the local run collects a target.

        True for a watchlist-only target whose source is in ``local_collection.sources``; a
        public board (even one that is also watchlisted) is never local.
        """
        target = self._target(target_name)
        return (
            target.cohort == WATCHLIST_COHORT
            and target.source in self.config.collection.local_collection.sources
        )

    def is_watchlist(self, target_name: str) -> bool:
        """Return whether a target's postings are on the watchlist (own or shared board)."""
        return self._target(target_name).name.casefold() in self._watchlisted

    def log_name(self, target_name: str) -> str:
        """Return the name to put in logs and errors: a label for watchlist-only targets.

        The CI console log is public. Public targets keep their names (and nothing says one is
        also watchlisted); a watchlist-only target appears only as ``watchlist#<hash>``.
        """
        target = self._targets_by_name.get(target_name.casefold())
        if target is not None and target.cohort == WATCHLIST_COHORT:
            return watchlist_label(target.name)
        return target_name

    def query_log_name(self, target_name: str, query_name: str) -> str:
        """Return the name to log for one query searched on a target.

        A watchlist query describes the jobs the owner looks for, so it appears only as
        ``watchlist#<hash>``; market queries (public config) keep their names. Watchlist
        queries only ever run on watchlist-only targets; the label depends on the query alone.
        """
        if query_name.casefold() in self._watchlist_query_names:
            return watchlist_label(query_name)
        return query_name

    def log_error(self, target_name: str, error: BaseException) -> object:
        """Return an error to log for a target: only its type and HTTP status if watchlist-only.

        Error text often quotes the board URL or token, so a watchlist-only target's error is
        reduced to what cannot name the board; the private run summary keeps the full text.
        """
        if self.log_name(target_name) == target_name:
            return error
        status = http_status(error)
        return type(error).__name__ + (f" (HTTP {status})" if status is not None else "")

    def target(self, target_name: str) -> ExtractorTarget:
        """Return one configured target by name (case-insensitive)."""
        return self._target(target_name)

    def _target(self, target_name: str) -> ExtractorTarget:
        target = self._targets_by_name.get(target_name.casefold())
        if target is None:
            raise ExtractorRegistryError(f"Unknown extractor target: {target_name}")
        return target

    @property
    def configured_names(self) -> list[str]:
        """Return all configured target names in declaration order."""
        return [target.name for target in self.targets.targets]

    @property
    def enabled_names(self) -> list[str]:
        """Return enabled target names in declaration order."""
        return [target.name for target in self.targets.targets if target.enabled]

    def create(
        self,
        target_name: str,
        *,
        client: httpx.Client | None = None,
        allow_disabled: bool = False,
        request_rate_per_minute: int | None = None,
    ) -> BaseExtractor:
        """Construct one configured target with shared storage and checkpoints.

        ``request_rate_per_minute`` replaces the source's own rate (the local run's slower one).
        """
        target = self._targets_by_name.get(target_name.casefold())
        if target is None:
            raise ExtractorRegistryError(f"Unknown extractor target: {target_name}")
        if not target.enabled and not allow_disabled:
            raise ExtractorRegistryError(
                f"Extractor target is disabled: {self.log_name(target.name)}"
            )
        policy = self.access_policy_for(target.name)
        if not policy.allows_automated_collection:
            raise ExtractorRegistryError(
                f"Extractor automation is prohibited for {self.log_name(target.name)} under "
                f"access policy {policy.value}"
            )

        if isinstance(target, GreenhouseTarget):
            extractor: BaseExtractor = GreenhouseExtractor(
                target.board_token,
                company_name=target.company_name,
                config=self.config,
                bronze_storage=self.bronze_storage,
                checkpoint_manager=self.checkpoint_manager,
                client=client,
            )
        elif isinstance(target, LeverTarget):
            extractor = LeverExtractor(
                target.site,
                company_name=target.company_name,
                config=self.config,
                bronze_storage=self.bronze_storage,
                checkpoint_manager=self.checkpoint_manager,
                client=client,
            )
        elif isinstance(target, AshbyTarget):
            extractor = AshbyExtractor(
                target.job_board_name,
                company_name=target.company_name,
                include_unlisted=target.include_unlisted,
                config=self.config,
                bronze_storage=self.bronze_storage,
                checkpoint_manager=self.checkpoint_manager,
                client=client,
            )
        elif isinstance(target, WorkdayTarget):
            extractor = WorkdayExtractor(
                target.host,
                target.tenant,
                target.site,
                company_name=target.company_name,
                page_size=target.page_size,
                config=self.config,
                bronze_storage=self.bronze_storage,
                checkpoint_manager=self.checkpoint_manager,
                client=client,
            )
        elif isinstance(target, NextEraTarget):
            extractor = NextEraExtractor(
                target.host,
                target.site,
                company_name=target.company_name,
                config=self.config,
                bronze_storage=self.bronze_storage,
                checkpoint_manager=self.checkpoint_manager,
                client=client,
            )
        elif isinstance(target, PhenomTarget):
            extractor = PhenomExtractor(
                target.host,
                target.tenant,
                target.site,
                locale=target.locale,
                path_prefix=target.path_prefix,
                company_name=target.company_name,
                config=self.config,
                bronze_storage=self.bronze_storage,
                checkpoint_manager=self.checkpoint_manager,
                client=client,
            )
        else:
            raise ExtractorRegistryError(f"Unsupported extractor source: {target.source}")

        if request_rate_per_minute is not None:
            extractor.set_request_rate(request_rate_per_minute)
        if target.cohort == WATCHLIST_COHORT:
            extractor.log_label = watchlist_label(target.name)
        log_event(
            "INFO",
            "Instantiated extractor target {target}",
            component="extractor_registry",
            event="extractor_instantiated",
            source=target.source,
            target=self.log_name(target.name),
            access_policy=policy.value,
        )
        return extractor

    def access_policy_for(self, target_name: str) -> SourceAccessPolicy:
        """Return the validated source access policy for one configured target."""
        target = self._targets_by_name.get(target_name.casefold())
        if target is None:
            raise ExtractorRegistryError(f"Unknown extractor target: {target_name}")
        definition = self.source_config.sources.get(target.source)
        if definition is None:
            raise ExtractorRegistryError(
                f"Target {self.log_name(target.name)} references unknown source: {target.source}"
            )
        return definition.access_policy

    def create_enabled(self, *, client: httpx.Client | None = None) -> dict[str, BaseExtractor]:
        """Construct every enabled target, keyed by configured target name."""
        return {name: self.create(name, client=client) for name in self.enabled_names}

    def _validate_source_references(self, targets: Iterable[ExtractorTarget]) -> None:
        """Ensure targets reference source plugins enabled at the source level."""
        source_config = self.source_config
        for target in targets:
            label = self.log_name(target.name)
            definition = source_config.sources.get(target.source)
            if definition is None:
                raise ExtractorRegistryError(
                    f"Target {label} references unknown source: {target.source}"
                )
            if target.enabled and (
                not definition.enabled or target.source not in source_config.enabled_sources
            ):
                raise ExtractorRegistryError(
                    f"Target {label} references disabled source: {target.source}"
                )
            if target.enabled and not definition.access_policy.allows_automated_collection:
                raise ExtractorRegistryError(
                    f"Target {label} cannot use access policy "
                    f"{definition.access_policy.value} for automated extraction"
                )


__all__ = ["ExtractorRegistry", "ExtractorRegistryError", "bronze_route"]
