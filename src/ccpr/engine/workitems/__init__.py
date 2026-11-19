"""Work-item tracking: a provider-agnostic interface (`WorkItemProvider`, see
`.provider`) with a `files` and a `youtrack` implementation, selected via
`ccpr.config.yml`'s `work_items.provider` through `get_provider()`.
"""

from .files import FilesWorkItemProvider
from .provider import (
    HealthStatus,
    Item,
    WorkItemError,
    WorkItemKeptChangingError,
    WorkItemNotFoundError,
    WorkItemProvider,
    WorkItemValidationError,
    same_login,
)
from .sprints import next_sprint_name
from .youtrack import YouTrackWorkItemProvider

__all__ = [
    "HealthStatus",
    "Item",
    "PROVIDER_CLASSES",
    "ProviderUnavailableError",
    "WorkItemError",
    "WorkItemKeptChangingError",
    "WorkItemNotFoundError",
    "WorkItemProvider",
    "WorkItemValidationError",
    "get_checked_provider",
    "get_provider",
    "next_sprint_name",
    "provider_class",
    "same_login",
]


class ProviderUnavailableError(WorkItemError):
    """The configured provider can't be used right now: its config is incomplete
    or its `health_check()` reports it unreachable/unusable.
    """


PROVIDER_CLASSES = {"files": FilesWorkItemProvider, "youtrack": YouTrackWorkItemProvider}


def provider_class(work_items_config):
    """The `WorkItemProvider` class `work_items_config.provider` names. Callers
    that must not construct a provider (setup, the init self-test, the session
    hook) ask the class for its class-level methods.
    """
    return PROVIDER_CLASSES[work_items_config.provider]


def get_provider(project_root, work_items_config, project_key=None):
    """The `WorkItemProvider` for `work_items_config.provider`.

    `project_key` (the config's `project.key`) only matters to the `files`
    provider, as the key of its sprint names.

    A `youtrack` provider without a `youtrack` block raises
    `WorkItemValidationError` (same vocabulary as other provider problems)
    rather than an `AttributeError` from the constructor.
    """
    return provider_class(work_items_config).from_config(project_root, work_items_config, project_key=project_key)


def get_checked_provider(project_root, work_items_config, project_key=None):
    """The provider for `work_items_config` (must not be `None`; callers check
    that first), health-checked before it is returned.

    Shared by `ccpr.engine.runs` and `ccpr.engine.gate`, which translate the
    error into their own layer's vocabulary, so one misconfiguration reads the
    same on every call path.

    Raises `ProviderUnavailableError` if the provider cannot be constructed
    (`WorkItemValidationError`) or reports itself unusable.
    """
    try:
        provider = get_provider(project_root, work_items_config, project_key=project_key)
    except WorkItemValidationError as exc:
        raise ProviderUnavailableError(str(exc)) from exc
    health = provider.health_check()
    if not health.ok:
        raise ProviderUnavailableError(f"the work-item tracker is not reachable/usable: {health.detail}")
    return provider
