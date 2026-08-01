from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.infrastructure.database import build_engine  # noqa: E402
from app.infrastructure.database.schema_preflight import inventory_schema  # noqa: E402
from app.settings import SettingsError  # noqa: E402


def main() -> int:
    engine = None
    try:
        engine = build_engine()
        payload = {"ok": True, "inventory": inventory_schema(engine).to_dict()}
        exit_code = 0
    except (SettingsError, SQLAlchemyError) as error:
        payload = {
            "ok": False,
            "error": {"code": "schema_inventory_failed", "message": str(error)},
        }
        exit_code = 1
    finally:
        if engine is not None:
            engine.dispose()
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
