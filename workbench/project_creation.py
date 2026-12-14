"""Publish new SQLite state only after the last authority check. ADR-0011, ADR-0035."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from .paths import ProjectError, pin_directory, plain_file


class CreationRace(Exception):
    """Re-read the winning directory and database through normal path checks."""


@contextmanager
def initial_database(database, missing, transaction):
    from . import operation_access

    project = database.parent
    # A file in the pinned root is never discovered as a project. For an
    # existing directory, keep staging within that already pinned directory.
    with NamedTemporaryFile(dir=project.parent if missing else project, delete=False) as stream:
        staged = Path(stream.name)
        identity = staged.stat()
    published = False
    try:
        with transaction(staged) as connection:
            yield connection
        if not plain_file(staged, single_link=True) or staged.stat().st_ino != identity.st_ino:
            raise ProjectError("project_changed", "The initial database changed.")
        try:
            if missing:
                operation_access.before_sql_commit()
                project.mkdir()
            with pin_directory(project) as pinned:
                if pinned != project:
                    raise ProjectError("project_changed", "The project path changed.")
                if plain_file(database, single_link=True):
                    raise CreationRace
                if not missing:
                    for suffix in ("-journal", "-wal", "-shm"):
                        if plain_file(database.with_name(database.name + suffix), single_link=True):
                            raise ProjectError("project_changed", "Check the existing database files.")
                    operation_access.before_sql_commit()
                # Windows rename fails if another creator published first.
                staged.rename(database)
                published = True
        except FileExistsError:
            raise CreationRace from None
    finally:
        if not published and plain_file(staged, single_link=True) and staged.stat().st_ino == identity.st_ino:
            staged.unlink()
