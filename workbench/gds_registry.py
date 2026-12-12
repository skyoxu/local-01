"""Verified Local 01 GDS catalog (AD-4, ADR-0031)."""

from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import stat

from .paths import ProjectError, attributes, pin_directory, pin_project_file


CATALOG_ROUTE = "/api/execution/gds-catalog"
RELEASE = "v0.7.2"
UPSTREAM_COMMIT = "2486f5f5f3b8870baa6cee4615a870c0330f441c"
PACKAGE_ROOT = Path(__file__).resolve().parents[1] / "logs" / "local01" / "tooling" / "gds-0.7.2"


@dataclass(frozen=True)
class Workflow:
    id: str
    route: str
    count: int
    digest: str


# The installed package is evidence to check against these constants.
_WORKFLOWS = (
    Workflow("gds-brainstorm-game", "direct", 8, "d4abb93ed3fb97a76c3eb1e20f40452b70cdcff95286bf9305dcd012610e31ea"),
    Workflow("gds-create-game-brief", "direct", 3, "280545a759cea5933ce41700a5190cf0a9590f9835eab12af78ecf555d5ded58"),
    Workflow("gds-create-narrative", "adapted", 16, "e114802b1c4439be96498ee9e22119e58544d926c27252c245cfa8732a39aa9d"),
    Workflow("gds-domain-research", "adapted", 9, "87cb481bb5ad357379da8f7e2fb7dfdb5aeabd9f745f4756bc81d1c7fd232733"),
    Workflow("gds-gdd", "adapted", 37, "85cf24204e2396ef7366de0391b6adc74762c836ff8d05a1ae0dd0d70afbdc36"),
    Workflow("gds-prd", "direct", 9, "85e5b82d9a42aa3af6f833164bbb859a21349674c97c13f98ffec127081b9d44"),
    Workflow("gds-ux", "adapted", 17, "d9d250f1ac7299ea3e9361dcbd4e3ef8bc70f598e42bc65d333f99b658d85f3d"),
)
_BY_ID = {workflow.id: workflow for workflow in _WORKFLOWS}
_MAX_RESOURCE_BYTES = 1024 * 1024


class GDSRegistry:
    def __init__(self, root: Path = PACKAGE_ROOT):
        self.root = root

    @staticmethod
    def routes() -> tuple[tuple[str, str], ...]:
        return tuple((workflow.id, workflow.route) for workflow in _WORKFLOWS)

    def catalog(self) -> dict:
        entries = []
        for workflow in _WORKFLOWS:
            diagnostic = None
            try:
                self.load(workflow.id)
            except ProjectError as error:
                diagnostic = error.code
            entries.append({"id": workflow.id, "route": workflow.route,
                            "available": diagnostic is None, "diagnostic": diagnostic})
        return {"release": RELEASE, "upstream_commit": UPSTREAM_COMMIT, "entries": entries}

    @staticmethod
    def require(workflow_id: str) -> Workflow:
        """Authorize an exact direct or delegated identifier."""
        if not isinstance(workflow_id, str) or workflow_id not in _BY_ID:
            raise ProjectError("gds_workflow_denied", "Select one of the seven registered GDS workflow IDs.")
        return _BY_ID[workflow_id]

    def load(self, workflow_id: str) -> tuple[Workflow, dict[str, bytes]]:
        workflow = self.require(workflow_id)
        path = self.root / workflow.id
        try:
            with ExitStack() as stack:
                for directory in (*reversed(path.parents), path):
                    if attributes(directory) is None:
                        raise FileNotFoundError
                    stack.enter_context(pin_directory(directory))
                files = {}
                self._read(path, "", files, workflow.count)
            manifest = "".join(f"{name}\t{sha256(files[name]).hexdigest()}\n" for name in sorted(files))
            if len(files) != workflow.count or sha256(manifest.encode("utf-8")).hexdigest() != workflow.digest:
                raise ValueError("The GDS manifest does not match.")
        except FileNotFoundError as error:
            raise ProjectError(
                "gds_package_missing", f"Provision the pinned Local 01 GDS {RELEASE} package at {self.root}.",
            ) from error
        except (OSError, ProjectError, ValueError, RecursionError) as error:
            raise ProjectError(
                "gds_package_invalid", f"Verify the file manifest of the pinned GDS {RELEASE} package at {self.root}.",
            ) from error
        return workflow, files

    def _read(self, directory: Path, prefix: str, files: dict[str, bytes], count: int) -> None:
        for child in directory.iterdir():
            name = prefix + child.name
            info = attributes(child)
            if info is not None and stat.S_ISDIR(info.st_mode):
                with pin_directory(child):
                    self._read(child, name + "/", files, count)
            else:
                if len(files) >= count:
                    raise ValueError("The GDS manifest contains unexpected files.")
                with pin_project_file(child) as pinned, pinned.open("rb") as stream:
                    data = stream.read(_MAX_RESOURCE_BYTES + 1)
                if len(data) > _MAX_RESOURCE_BYTES:
                    raise ValueError("A GDS resource exceeds the manifest size bound.")
                files[name] = data
