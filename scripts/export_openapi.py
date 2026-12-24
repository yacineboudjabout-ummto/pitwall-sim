"""Write the API schema that the dashboard's types are generated from.

Run it after a change to the API, then `pnpm types` in `frontend/`. A test fails while the file is
out of date.
"""

import json
import tempfile
from pathlib import Path

from pitwall.api.app import create_app

TARGET = Path(__file__).parents[1] / "frontend" / "openapi.json"


def schema() -> str:
    with tempfile.TemporaryDirectory() as folder:
        return json.dumps(create_app(Path(folder)).openapi(), indent=2) + "\n"


if __name__ == "__main__":
    TARGET.write_text(schema())
    print(f"Wrote {TARGET}")
