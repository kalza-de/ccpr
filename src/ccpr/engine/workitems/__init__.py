"""Work-item tracking: a provider-agnostic interface (`WorkItemProvider`, see
`.provider`) with a `files` and a `youtrack` implementation, selected via
`ccpr.config.yml`'s `work_items.provider` through `get_provider()`.
"""

from .. import gitops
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
    "ProviderUnavailableError",
    "WorkItemError",
    "WorkItemKeptChangingError",
    "WorkItemNotFoundError",
    "WorkItemProvider",
    "WorkItemValidationError",
    "get_checked_provider",
    "get_provider",
    "next_sprint_name",
    "same_login",
]


class ProviderUnavailableError(WorkItemError):
    """The configured provider can't be used right now: its config is incomplete
    or its `health_check()` reports it unreachable/unusable.
    """


def get_provider(project_root, work_items_config, project_key=None):
    """The `WorkItemProvider` for `work_items_config.provider`.

    `project_key` (the config's `project.key`) only matters to the `files`
    provider, as the key of its sprint names.

    A `youtrack` provider without a `youtrack` block raises
    `WorkItemValidationError` (same vocabulary as other provider problems)
    rather than an `AttributeError` from the constructor.
    """
    if work_items_config.provider == "files":
        return FilesWorkItemProvider(
            project_root,
            project_key=project_key,
            commit=lambda relative_path, message: gitops.commit_changes(project_root, [relative_path], message),
        )
    if work_items_config.youtrack is None:
        raise WorkItemValidationError("work_items.youtrack: required when provider is 'youtrack'")
    return YouTrackWorkItemProvider(project_root, work_items_config.youtrack)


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
