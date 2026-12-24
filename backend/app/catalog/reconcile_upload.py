import argparse
from uuid import UUID

from sqlalchemy.exc import OperationalError, TimeoutError

from app.catalog.storage import StorageUnavailable
from app.catalog.uploads import finish_upload


def main() -> None:
    parser = argparse.ArgumentParser(description="Confirm an interrupted PDF upload against private storage.")
    parser.add_argument("version_id", type=UUID)
    args = parser.parse_args()

    try:
        if not finish_upload(args.version_id):
            parser.exit(1, "No matching stored PDF found. Retry the original upload with the same Idempotency-Key.\n")
    except (OperationalError, TimeoutError, StorageUnavailable):
        parser.exit(1, "Could not confirm the PDF. Check database and object storage availability.\n")
    print(f"PDF version {args.version_id} is stored.")


if __name__ == "__main__":
    main()
