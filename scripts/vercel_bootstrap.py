import os
import subprocess
import sys


def main():
    direct_url = os.getenv("POSTGRES_URL_NON_POOLING")
    if direct_url:
        os.environ["DATABASE_URL"] = direct_url

    for command in (
        (sys.executable, "-m", "alembic", "upgrade", "head"),
        (sys.executable, "-m", "backend.seed.seed"),
    ):
        subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
