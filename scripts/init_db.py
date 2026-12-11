"""Create/upgrade the database schema by running Alembic migrations."""
from alembic import command
from alembic.config import Config


def main() -> None:
    command.upgrade(Config("alembic.ini"), "head")
    print("Database schema is up to date.")


if __name__ == "__main__":
    main()
