"""Create a sprint with a given name in a provider's store, for tests that need
a sprint to exist. The provider interface only creates the next numbered sprint
(`create_next_sprint()`), so a test that wants a specific name writes it through
the provider's own storage. Not collected by pytest itself -- imported
explicitly, hence the leading underscore.
"""

from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
from ccpr.schema.workitem import Sprint


def add_sprint(provider, name):
    """Add the sprint `name` to `provider`'s store and return it as a `Sprint`."""
    if isinstance(provider, YouTrackWorkItemProvider):
        provider._post_sprint(name)
        return Sprint(name=name)
    with provider._locked():
        return provider._write_new_sprint(provider._load_universe(), name)
