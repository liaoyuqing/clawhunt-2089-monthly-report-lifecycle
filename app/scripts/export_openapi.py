from __future__ import annotations

import json
import sys
from pathlib import Path

from ..main import create_app


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    target = Path(argv[0]) if argv else Path("docs/openapi.json")
    app = create_app()
    spec = app.openapi()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths = len(spec.get("paths", {}))
    print(json.dumps({"target": str(target), "paths": paths, "version": spec.get("openapi")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
