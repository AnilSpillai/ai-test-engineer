from __future__ import annotations

import json

from ai_test_engineer.analyzer import analyze_repository
from ai_test_engineer.generator import generate_suites


def test_analyze_repository_discovers_stack_api_and_ui(tmp_path):
    repo = tmp_path / "sample-project"
    repo.mkdir()
    (repo / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {
                    "react": "^18.0.0",
                    "next": "^14.0.0",
                    "express": "^4.0.0",
                    "pg": "^8.0.0",
                }
            }
        ),
        encoding="utf-8",
    )
    (repo / "openapi.json").write_text(
        json.dumps(
            {
                "openapi": "3.0.0",
                "paths": {
                    "/login": {
                        "post": {
                            "operationId": "login",
                            "requestBody": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "required": ["email", "password"],
                                            "properties": {
                                                "email": {"type": "string"},
                                                "password": {"type": "string"},
                                            },
                                        }
                                    }
                                }
                            },
                            "responses": {"200": {"description": "OK"}},
                        }
                    },
                    "/users/{id}": {
                        "get": {
                            "operationId": "getUser",
                            "parameters": [{"name": "id", "in": "path", "required": True}],
                            "responses": {
                                "200": {
                                    "content": {
                                        "application/json": {
                                            "schema": {
                                                "type": "object",
                                                "required": ["id", "email"],
                                                "properties": {"id": {"type": "integer"}, "email": {"type": "string"}},
                                            }
                                        }
                                    }
                                }
                            },
                        }
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    page = repo / "app" / "login" / "page.tsx"
    page.parent.mkdir(parents=True)
    page.write_text(
        """
import React from 'react';
export default function Login() {
  return <form><input name="email" required /><input name="password" type="password" required /><button>Login</button></form>;
}
""",
        encoding="utf-8",
    )

    discovery = analyze_repository(repo)

    assert "Next.js" in discovery.tech_profile.frontend
    assert "Express" in discovery.tech_profile.backend
    assert "PostgreSQL" in discovery.tech_profile.database
    assert {(endpoint.method, endpoint.path) for endpoint in discovery.endpoints} == {("POST", "/login"), ("GET", "/users/{id}")}
    assert any(page.path == "/login" and page.auth_related for page in discovery.pages)


def test_generate_suites_writes_api_ui_integration_and_smoke(tmp_path):
    repo = tmp_path / "sample-project"
    repo.mkdir()
    (repo / "openapi.json").write_text(
        json.dumps({"openapi": "3.0.0", "paths": {"/products": {"get": {"responses": {"200": {"description": "OK"}}}}}}),
        encoding="utf-8",
    )
    page = repo / "pages" / "products.tsx"
    page.parent.mkdir()
    page.write_text("<button>Add Product</button><input name='search' />", encoding="utf-8")

    discovery = analyze_repository(repo)
    generated = generate_suites(discovery, tmp_path / "out")

    assert generated.api_test_cases >= 2
    assert generated.ui_test_cases >= 2
    assert generated.integration_test_cases == 1
    assert generated.smoke_test_cases == 2
    assert (generated.root / "tests" / "api" / "test_products_api.py").exists()
    assert (generated.root / "tests" / "ui" / "test_navigation_ui.py").exists()
    assert (generated.root / "tests" / "integration" / "test_api_ui_integration.py").exists()
    assert (generated.root / "tests" / "smoke" / "test_api_smoke.py").exists()
