
import json
from pathlib import Path

from main import app


def export_openapi():
    project_root = Path(__file__).resolve().parent.parent

    output_path = project_root / "docs" / "openapi.json"

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    schema = app.openapi()

    output_path.write_text(
        json.dumps(
            schema,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    endpoint_count = sum(
        method in {
            "get", "post", "put", "patch",
            "delete", "head", "options", "trace",
        }
        for methods in schema["paths"].values()
        for method in methods
    )

    print(f"OpenAPI exported to: {output_path}")
    print(f"API title: {schema['info']['title']}")
    print(f"OpenAPI version: {schema['openapi']}")
    print(f"Total endpoints: {endpoint_count}")


if __name__ == "__main__":
    export_openapi()
