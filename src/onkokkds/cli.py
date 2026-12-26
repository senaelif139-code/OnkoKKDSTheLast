"""Komut satırı: veritabanını hazırla ve hekim hesabı aç.

Kullanım (proje kökünden):
    python -m onkokkds.cli init-db
    python -m onkokkds.cli create-doctor --email hekim@ornek.com --name "Dr. Ad Soyad"
"""

from __future__ import annotations

import argparse
import getpass
import sys

from .config import Settings, validate_settings
from .db import Base, make_engine, make_session_factory
from .services import DomainError, register_doctor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="onkokkds", description="OnkoKKDS yönetim komutları")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Veritabanı tablolarını oluşturur")
    create = commands.add_parser("create-doctor", help="Yeni hekim hesabı açar")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    args = parser.parse_args(argv)

    settings = Settings()
    validate_settings(settings)
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)

    if args.command == "init-db":
        print(f"Veritabanı hazır: {settings.database_url}")
        return 0

    password = getpass.getpass("Parola (en az 12 karakter): ")
    if password != getpass.getpass("Parola tekrar: "):
        print("Parolalar eşleşmiyor.", file=sys.stderr)
        return 1

    session_factory = make_session_factory(engine)
    with session_factory() as db:
        try:
            doctor = register_doctor(db, args.email, args.name, password)
        except DomainError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    print(f"Hekim hesabı oluşturuldu: {doctor.email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
