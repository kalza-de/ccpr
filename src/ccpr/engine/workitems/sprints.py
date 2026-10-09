"""Sprint naming: a sprint is called `<KEY> Sprint <N>`, N a project-wide
counter. The key is decided by the provider (`WorkItemProvider.sprint_key()`).
"""

import re


def next_sprint_name(key, existing_names):
    """`<key> Sprint <N>` with N one above the highest number among
    `existing_names` carrying exactly that prefix. Other names are ignored,
    and a gap in the numbering is not refilled. N has at most nine digits: a
    longer number (tracker text is not trusted) is ignored, not counted.
    """
    pattern = re.compile(rf"{re.escape(key)} Sprint ([0-9]{{1,9}})")
    numbers = [int(m.group(1)) for m in (pattern.fullmatch(name) for name in existing_names) if m]
    return f"{key} Sprint {max(numbers, default=0) + 1}"

