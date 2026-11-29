"""Publish a validated starter configuration without replacing existing files."""

import json
import os
import stat
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from seed.config import SAFETY_PLACEHOLDER, parse_config
from seed.planning.selection import MAX_ROWS


def _starter_config(schema: str = "public") -> str:
    quoted_schema = json.dumps(schema, ensure_ascii=False)
    return f"""\
# Seed configuration format version. Keep this at 1.
version = 1

[database]
# Seed supports the PostgreSQL driver.
driver = "postgresql"
# Set this environment variable to your development or test database URL.
url_env = "DATABASE_URL"
# Exact name of the schema containing the tables you want to seed.
schema = {quoted_schema}
# Seconds to wait for a connection (2–60).
connect_timeout = 5

[generation]
# Rows per selected table unless overridden for that table.
default_rows = 100
# Rows processed in each batch (1–10,000).
batch_size = 1000
# Faker locale for generated names, addresses, and other localized values.
locale = "en_US"
# Change this number to generate a different dataset. Reuse it to repeat a run.
random_seed = 0
# Fixed timestamp used to generate dates and times. Include a UTC offset.
reference_time = 2025-01-01T00:00:00Z
# Default chance of generating NULL in nullable columns, from 0 to 1.
null_rate = 0.05

# Fill in this section before running seed apply or seed apply --dry-run.
[safety]
# Set to "development" for a development database or "test" for a test database.
environment = "{SAFETY_PLACEHOLDER}"
# Set to true only if you intend to append rows to tables that already have data.
allow_existing_data = false

# Seed verifies this target against your connection before any writes.
[safety.target]
# Host in your database URL. Use 127.0.0.1 for the guide's local database.
host = "127.0.0.1"
# Port in your database URL. The guide uses 55432. PostgreSQL usually uses 5432.
port = 55432
# Exact database name from your URL. The guide uses "seed_demo".
database = "{SAFETY_PLACEHOLDER}"
# Exact schema name. Match the schema Seed selects for this run.
schema = {quoted_schema}

# Without any table sections, Seed selects all ordinary tables in the schema.
# Add a section per table you want to select, using its exact name.
# [tables.customers]
# Number of new rows to generate for this table.
# rows = 10

# Reuse keys from an existing parent table during seed apply.
# [tables.countries]
# rows = 0
# reuse_existing = true

# Optional column overrides. Use an existing table and column name.
# [rules.customers.email]
# Generate unique email addresses across the new rows.
# generator = "email"
# unique = true

# Pick from a fixed list of values allowed by the column.
# [rules.customers.status]
# generator = "choice"
# values = ["active", "pending"]

# Generate integers between inclusive bounds.
# [rules.customers.age]
# generator = "integer"
# min = 18
# max = 65
"""


def initialize_config(path: Path, *, starter: Callable[[], str] | None = None) -> bool:
    """Return whether a new starter file was published."""
    try:
        return _publish(path, starter)
    except OSError:
        raise OSError("Could not create the configuration file.") from None


def _publish(path: Path, starter: Callable[[], str] | None) -> bool:
    if _existing_regular_file(path):
        return False

    contents = starter() if starter is not None else _starter_config()
    parse_config(contents)
    with TemporaryDirectory(prefix=".seed-init-", dir=path.parent) as directory:
        staged = Path(directory) / "seed.toml"
        with staged.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(contents)
        try:
            os.link(staged, path)
        except FileExistsError:
            if _existing_regular_file(path):
                return False
            raise
    return True


def guided_starter(prompt: Callable[[str], str], feedback: Callable[[str], None]) -> str:
    """Collect only the schema, tables, and row counts for a new config."""
    while True:
        schema = prompt("Schema [public]: ") or "public"
        if schema.isprintable() and schema.strip():
            break
        feedback("Enter a schema name with printable characters.")

    contents = _starter_config(schema)
    tables: set[str] = set()
    remaining = MAX_ROWS
    while remaining:
        question = "Table name: " if not tables else "Another table (Enter to finish): "
        table = prompt(question)
        if not table and tables:
            break
        if not table.isprintable() or not table.strip():
            feedback("Enter an exact table name with printable characters.")
            continue
        if table in tables:
            feedback("That table is already selected. Enter a different table.")
            continue
        default = min(10, remaining)
        while True:
            answer = prompt(f"Rows to generate [{default}]: ").strip()
            try:
                rows = int(answer) if answer else default
            except ValueError:
                rows = 0
            if 1 <= rows <= remaining:
                break
            feedback(f"Enter a whole number from 1 to {remaining:,}.")
        tables.add(table)
        remaining -= rows
        contents += (
            f"\n[tables.{json.dumps(table, ensure_ascii=False)}]\n"
            f"# Number of new rows to generate for this table.\nrows = {rows}\n"
        )
    return contents


def _existing_regular_file(path: Path) -> bool:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode):
        raise OSError("Configuration path is not a regular file.")
    return True
