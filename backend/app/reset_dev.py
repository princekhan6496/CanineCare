"""Destructively reset the configured local development database and reseed demo data."""
import argparse
from sqlalchemy import text
from app.db import engine
from app.seed import main as seed_main


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--yes', action='store_true', help='Confirm destructive reset')
    args = parser.parse_args()
    if not args.yes:
        parser.error('Pass --yes to confirm truncating every application table in the configured database')
    with engine.begin() as conn:
        rows = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'")).scalars().all()
        if rows:
            quoted = ', '.join('"' + name.replace('"', '""') + '"' for name in rows)
            conn.execute(text(f'TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE'))
    seed_main()
    print('Development database reset and demo data re-seeded.')


if __name__ == '__main__':
    main()
