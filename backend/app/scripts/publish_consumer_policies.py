"""Publish approved UTF-8 policy copies without rewriting existing versions."""

import argparse
from datetime import datetime
from pathlib import Path
import re

from sqlalchemy.exc import IntegrityError

from app.db.session import SessionLocal
from app.models.consumer_access import ConsumerPolicyDocument


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--effective-at", required=True, help="ISO 8601 with timezone")
    parser.add_argument("--document", nargs=4, action="append", required=True,
                        metavar=("KIND", "VERSION", "TITLE", "BODY_FILE"))
    args = parser.parse_args()
    try:
        effective = datetime.fromisoformat(args.effective_at)
        if effective.utcoffset() is None:
            parser.error("--effective-at must include a timezone")
        documents = {}
        for kind, version, title, path in args.document:
            if kind not in {"terms", "privacy"} or kind in documents:
                parser.error("provide at most one terms and one privacy document")
            body = Path(path).read_text(encoding="utf-8").strip()
            title = title.strip()
            if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", version) or not 1 <= len(title) <= 120 or not body:
                parser.error("a version, title and nonempty body are required")
            documents[kind] = dict(kind=kind, version=version, title=title, body=body, effective_at=effective)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

    with SessionLocal() as db:
        for kind, data in documents.items():
            existing = db.get(ConsumerPolicyDocument, (kind, data["version"]))
            if existing:
                if any(getattr(existing, field) != value for field, value in data.items()):
                    parser.error(f"{kind} {data['version']} already exists. Publish corrections under a new version.")
            else:
                db.add(ConsumerPolicyDocument(**data))
        try:
            db.commit()
        except IntegrityError:
            parser.error("a different version already uses this effective time")
    for kind, data in documents.items():
        print(f"{kind} {data['version']} {effective.isoformat()}")


if __name__ == "__main__":
    main()
