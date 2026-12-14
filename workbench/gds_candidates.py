"""Validate the exact native file set (AD-6, ADR-0031)."""


def _artifact_contents(expected, artifacts):
    if not isinstance(artifacts, list) or len(artifacts) != len(expected):
        raise ValueError("Invalid GDS candidate count.")
    contents = {}
    for artifact in artifacts:
        if not isinstance(artifact, dict) or set(artifact) != {"name", "markdown"}:
            raise ValueError("Invalid GDS candidate shape.")
        name, markdown = artifact["name"], artifact["markdown"]
        if (name not in expected or name in contents or not isinstance(markdown, str)
                or not markdown.strip() or "\x00" in markdown or len(markdown.encode("utf-8")) > 64 * 1024):
            raise ValueError("Invalid GDS candidate.")
        contents[name] = markdown
    return tuple((name, contents[name]) for name in expected)
