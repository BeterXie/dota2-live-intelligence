from __future__ import annotations

import json
import sys
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.infrastructure.database import build_engine  # noqa: E402
from app.infrastructure.database.schema_preflight import run_preflight  # noqa: E402
from app.settings import SettingsError  # noqa: E402


def main() -> int:
    engine = None
    try:
        engine = build_engine()
        report = run_preflight(engine, require_dli_revision=True)
        payload = {"ok": report.ready, "preflight": report.to_dict()}
        exit_code = 0 if report.ready else 1
    except (SettingsError, SQLAlchemyError) as error:
        payload = {
            "ok": False,
            "error": {"code": "migration_preflight_failed", "message": str(error)},
        }
        exit_code = 1
    finally:
        if engine is not None:
            engine.dispose()
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
