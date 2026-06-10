from __future__ import annotations

import json
import re
from pathlib import Path

from .api_discovery import discover_api_endpoints
from .file_scanner import iter_files, read_text
from .models import DiscoveryResult, TechProfile
from .ui_discovery import discover_ui_pages


def analyze_repository(repo_path: Path, max_files: int = 8000) -> DiscoveryResult:
    repo_path = repo_path.resolve()
    profile = detect_technologies(repo_path, max_files=max_files)
    endpoints = discover_api_endpoints(repo_path, max_files=max_files)
    pages = discover_ui_pages(repo_path, profile.frontend, max_files=max_files)
    return DiscoveryResult(repo_path=repo_path, tech_profile=profile, endpoints=endpoints, pages=pages)


def detect_technologies(repo_path: Path, max_files: int = 8000) -> TechProfile:
    profile = TechProfile(repository=repo_path.name)
    file_names: set[str] = set()
    package_jsons: list[dict[str, object]] = []
    text_blobs: list[str] = []

    for path in iter_files(repo_path, max_files=max_files):
        file_names.add(path.name.lower())
        lower_name = path.name.lower()
        if lower_name == "package.json":
            package_jsons.append(_load_json(path))
        elif lower_name in {"requirements.txt", "pyproject.toml", "pipfile", "poetry.lock", "pom.xml", "build.gradle", "build.gradle.kts", "go.mod", "gemfile", "composer.json", "cargo.toml"}:
            text_blobs.append(read_text(path).lower())

    deps = _dependencies_from_package_jsons(package_jsons)
    all_text = "\n".join(text_blobs + [" ".join(sorted(deps))])

    profile.package_managers = _detect_package_managers(file_names)
    profile.frontend = _detect_frontend(deps, all_text, file_names)
    profile.backend = _detect_backend(deps, all_text, file_names)
    profile.database = _detect_database(deps, all_text)
    profile.test_frameworks = _detect_test_frameworks(deps, all_text)
    return profile


def _load_json(path: Path) -> dict[str, object]:
    try:
        return json.loads(read_text(path))
    except Exception:
        return {}


def _dependencies_from_package_jsons(package_jsons: list[dict[str, object]]) -> set[str]:
    deps: set[str] = set()
    for package in package_jsons:
        for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
            value = package.get(section, {})
            if isinstance(value, dict):
                deps.update(str(dep).lower() for dep in value)
    return deps


def _detect_package_managers(file_names: set[str]) -> list[str]:
    managers = []
    checks = {
        "npm": "package-lock.json",
        "Yarn": "yarn.lock",
        "pnpm": "pnpm-lock.yaml",
        "pip": "requirements.txt",
        "Poetry": "poetry.lock",
        "Maven": "pom.xml",
        "Gradle": "build.gradle",
        "Go modules": "go.mod",
        "Bundler": "gemfile",
        "Composer": "composer.json",
        "Cargo": "cargo.toml",
    }
    for manager, file_name in checks.items():
        if file_name in file_names:
            managers.append(manager)
    return managers


def _detect_frontend(deps: set[str], text: str, file_names: set[str]) -> list[str]:
    found = []
    checks = [
        ("Next.js", ("next",)),
        ("React", ("react", "react-dom", "@vitejs/plugin-react")),
        ("Vue", ("vue", "@vitejs/plugin-vue", "nuxt")),
        ("Angular", ("@angular/core", "@angular/cli")),
        ("Svelte", ("svelte", "@sveltejs/kit")),
        ("Vite", ("vite",)),
        ("Tailwind CSS", ("tailwindcss",)),
        ("Bootstrap", ("bootstrap",)),
    ]
    for label, tokens in checks:
        if any(token in deps or token in text for token in tokens):
            found.append(label)
    if "index.html" in file_names and not found:
        found.append("HTML")
    return found


def _detect_backend(deps: set[str], text: str, file_names: set[str]) -> list[str]:
    found = []
    checks = [
        ("Express", ("express",)),
        ("NestJS", ("@nestjs/core",)),
        ("Koa", ("koa",)),
        ("FastAPI", ("fastapi",)),
        ("Flask", ("flask",)),
        ("Django", ("django",)),
        ("Spring Boot", ("spring-boot", "org.springframework.boot")),
        ("ASP.NET Core", ("microsoft.aspnetcore", "webapplication.createbuilder")),
        ("Gin", ("github.com/gin-gonic/gin",)),
        ("Rails", ("rails",)),
        ("Laravel", ("laravel/framework",)),
    ]
    for label, tokens in checks:
        if any(token in deps or token in text for token in tokens):
            found.append(label)
    if any(name in file_names for name in ("manage.py", "app.py", "main.py")) and not any(item in found for item in ("FastAPI", "Flask", "Django")):
        found.append("Python backend")
    return found


def _detect_database(deps: set[str], text: str) -> list[str]:
    found = []
    checks = [
        ("PostgreSQL", ("postgres", "postgresql", "psycopg", "pg")),
        ("MySQL", ("mysql", "pymysql", "mysqlclient")),
        ("SQLite", ("sqlite", "sqlite3")),
        ("MongoDB", ("mongodb", "mongoose", "pymongo")),
        ("H2", ("com.h2database", "h2database", "jdbc:h2", "org.h2.driver")),
        ("Redis", ("redis",)),
        ("Prisma", ("prisma", "@prisma/client")),
        ("Sequelize", ("sequelize",)),
        ("SQLAlchemy", ("sqlalchemy",)),
        ("TypeORM", ("typeorm",)),
    ]
    for label, tokens in checks:
        if any(token in deps or re.search(rf"\b{re.escape(token)}\b", text) for token in tokens):
            found.append(label)
    return found


def _detect_test_frameworks(deps: set[str], text: str) -> list[str]:
    found = []
    checks = [
        ("PyTest", ("pytest",)),
        ("Playwright", ("playwright", "@playwright/test", "pytest-playwright")),
        ("Jest", ("jest",)),
        ("Vitest", ("vitest",)),
        ("Cypress", ("cypress",)),
        ("JUnit", ("junit",)),
        ("RSpec", ("rspec",)),
    ]
    for label, tokens in checks:
        if any(token in deps or token in text for token in tokens):
            found.append(label)
    return found
