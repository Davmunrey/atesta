"""CI supply-chain policy: the lock is enforced, CI tools are pinned and cooled down, and the
dependency audit reads the locked project dependencies (not the tool's own environment)."""

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"


def _steps() -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for job in yaml.safe_load(path.read_text())["jobs"].values():
            steps += job.get("steps", [])
    return steps


def _commands() -> list[str]:
    lines = (line.strip() for step in _steps() for line in step.get("run", "").splitlines())
    return [line for line in lines if line]


def test_uv_sync_enforces_the_lock() -> None:
    syncs = [c for c in _commands() if c.startswith("uv sync")]
    assert syncs
    assert [c for c in syncs if "--locked" not in c and "--frozen" not in c] == []


def test_uvx_tools_are_pinned_and_cooled_down() -> None:
    tools = [c for c in _commands() if c.startswith("uvx ")]
    assert tools
    unpinned = [c for c in tools if "--exclude-newer" not in c or not re.search(r"==\d", c)]
    assert unpinned == []


def test_dependency_audit_reads_the_exported_lock() -> None:
    audits = [c for c in _commands() if "pip-audit" in c]
    assert audits
    assert all(" -r " in c and "--require-hashes" in c for c in audits)
    assert any(c.startswith("uv export") and "--locked" in c for c in _commands())


def test_checkout_does_not_persist_the_token() -> None:
    checkouts = [s for s in _steps() if s.get("uses", "").startswith("actions/checkout@")]
    assert checkouts
    assert all(s.get("with", {}).get("persist-credentials") is False for s in checkouts)


def test_setup_uv_pins_the_uv_version() -> None:
    setups = [s for s in _steps() if s.get("uses", "").startswith("astral-sh/setup-uv@")]
    assert setups
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", s.get("with", {}).get("version", "")) for s in setups)


def test_dependabot_keeps_the_seven_day_cooldown() -> None:
    """Version updates wait 7 days, like uv exclude-newer and pnpm minimumReleaseAge; every
    ecosystem the repo uses is covered."""
    config = yaml.safe_load((WORKFLOWS.parent / "dependabot.yml").read_text())
    updates = config["updates"]
    assert {u["package-ecosystem"] for u in updates} == {
        "uv",
        "npm",
        "github-actions",
        "opentofu",
        "docker",
        "docker-compose",
    }
    assert all(u.get("cooldown", {}).get("default-days", 0) >= 7 for u in updates)


def test_every_digest_pinned_image_is_kept_current() -> None:
    """Base images are pinned by tag and digest; Dependabot moves the digest (#259)."""
    root = WORKFLOWS.parents[1]
    config = yaml.safe_load((WORKFLOWS.parent / "dependabot.yml").read_text())
    docker = next(u for u in config["updates"] if u["package-ecosystem"] == "docker")
    compose = next(u for u in config["updates"] if u["package-ecosystem"] == "docker-compose")
    dockerfiles = {
        "/" + str(p.parent.relative_to(root))
        for p in root.glob("**/Dockerfile*")  # Dependabot reads Dockerfile.<name> in a folder too
        if p.suffix != ".dockerignore" and "node_modules" not in p.parts and ".venv" not in p.parts
    }
    assert dockerfiles and dockerfiles <= set(docker["directories"])
    assert compose["directory"] == "/" and (root / "compose.yaml").exists()


def npm_audits(workflow: dict[str, Any]) -> list[str]:
    """The npm audits of the security job that can fail it (#592)."""
    lines = "\n".join(s.get("run", "") for s in workflow["jobs"]["security"]["steps"]).splitlines()
    return [
        line.strip()
        for line in lines
        if line.strip().startswith("pnpm audit") and not re.search(r"\|\||;|--prod|--ignore", line)
    ]


def test_ci_audits_the_npm_lockfile_as_well_as_python() -> None:
    """pip-audit reads no npm package: cross-spawn and vite advisories passed CI (#592)."""
    workflow = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())
    assert npm_audits(workflow) == ["pnpm audit --audit-level high"]
    for softened in ("pnpm audit --prod --audit-level high", "pnpm audit || true"):
        planted = {"jobs": {"security": {"steps": [{"run": softened}]}}}
        assert npm_audits(planted) == []


def test_ci_uses_the_same_postgres_image_as_compose() -> None:
    """Dependabot does not update workflow service images, so CI follows compose.yaml (#259)."""
    root = WORKFLOWS.parents[1]
    compose = yaml.safe_load((root / "compose.yaml").read_text())
    pinned = {s["image"] for s in compose["services"].values() if "postgres" in s.get("image", "")}
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())
    services = {
        svc["image"]
        for job in ci["jobs"].values()
        for svc in job.get("services", {}).values()
        if "postgres" in svc.get("image", "")
    }
    assert len(pinned) == 1 and services == pinned


def test_node_types_follow_the_runtime_major() -> None:
    """@types/node stays on the Node runtime major; Dependabot may not bump it alone."""
    web = WORKFLOWS.parents[1] / "apps" / "web"
    runtime = (web / ".nvmrc").read_text().strip().split(".")[0]
    types = json.loads((web / "package.json").read_text())["devDependencies"]["@types/node"]
    assert types.lstrip("^~").split(".")[0] == runtime
    config = yaml.safe_load((WORKFLOWS.parent / "dependabot.yml").read_text())
    npm = next(u for u in config["updates"] if u["package-ecosystem"] == "npm")
    assert {"dependency-name": "@types/node", "update-types": ["version-update:semver-major"]} in (
        npm.get("ignore", [])
    )


def test_web_tooling_reads_the_pnpm_workspace_root() -> None:
    """One pnpm workspace at the root (ADR-017): Dependabot and every pnpm setup use its lock."""
    root = WORKFLOWS.parents[1]
    assert (root / "pnpm-lock.yaml").exists() and (root / "pnpm-workspace.yaml").exists()
    config = yaml.safe_load((WORKFLOWS.parent / "dependabot.yml").read_text())
    npm = next(u for u in config["updates"] if u["package-ecosystem"] == "npm")
    assert npm["directory"] == "/"
    pnpm = [s for s in _steps() if s.get("uses", "").startswith("pnpm/action-setup@")]
    node = [s for s in _steps() if s.get("with", {}).get("cache") == "pnpm"]
    assert pnpm and all(s["with"]["package_json_file"] == "package.json" for s in pnpm)
    assert node and all(s["with"]["cache-dependency-path"] == "pnpm-lock.yaml" for s in node)
    assert json.loads((root / "package.json").read_text())["packageManager"].startswith("pnpm@")


# Workflow hardening (issue #106). Each check takes the workflow directory as an argument so a
# planted copy in tmp_path can prove it fails.

WRITE_SCOPES = re.compile(r":\s*write\b")
PINNED = re.compile(r"uses:\s*[\w.-]+/[\w./-]+@[0-9a-f]{40}\s+#\s*v\d")


def _workflow_files(root: Path = WORKFLOWS) -> list[Path]:
    return sorted(root.glob("*.yml"))


def unpinned_actions(root: Path = WORKFLOWS) -> list[str]:
    bad = []
    for path in _workflow_files(root):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            stripped = line.strip().removeprefix("- ")
            if not stripped.startswith("uses:") or stripped.startswith("uses: ./"):
                continue
            if not PINNED.match(stripped):
                bad.append(f"{path.name}:{number}: {stripped}")
    return bad


def top_level_write(root: Path = WORKFLOWS) -> list[str]:
    bad = []
    for path in _workflow_files(root):
        permissions = yaml.safe_load(path.read_text()).get("permissions")
        if not isinstance(permissions, dict):
            bad.append(f"{path.name}: no top-level permissions map")
        elif "write" in permissions.values():
            bad.append(f"{path.name}: top-level write")
    return bad


def jobs_without_timeout(root: Path = WORKFLOWS) -> list[str]:
    bad = []
    for path in _workflow_files(root):
        for name, job in yaml.safe_load(path.read_text())["jobs"].items():
            if "uses" not in job and "timeout-minutes" not in job:
                bad.append(f"{path.name}: {name}")
    return bad


def test_every_action_is_pinned_to_a_commit_with_its_version() -> None:
    assert unpinned_actions() == []


def test_no_workflow_grants_write_at_the_top_level() -> None:
    assert top_level_write() == []


def test_every_job_has_a_timeout() -> None:
    assert jobs_without_timeout() == []


def test_ci_cancels_only_superseded_pull_request_runs() -> None:
    concurrency = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["concurrency"]
    assert "pull_request.number" in concurrency["group"]
    assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"


PLANTED = """
name: planted
on: [push]
permissions:
  contents: write
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@0123456789abcdef0123456789abcdef01234567
"""


def test_the_guards_catch_a_planted_workflow(tmp_path: Path) -> None:
    (tmp_path / "planted.yml").write_text(PLANTED)
    assert len(unpinned_actions(tmp_path)) == 2  # a tag, and a SHA with no version comment
    assert top_level_write(tmp_path) == ["planted.yml: top-level write"]
    assert jobs_without_timeout(tmp_path) == ["planted.yml: build"]


# The main-branch ruleset (issue #112) requires exactly the CI jobs, so a job added to ci.yml
# without being required, or a required name no job produces (which blocks every merge), fails.

RULESET = WORKFLOWS.parent / "rulesets" / "main-branch.json"


def ruleset_gaps(ruleset: dict[str, Any], workflow: dict[str, Any]) -> tuple[set[str], set[str]]:
    rule = next(r for r in ruleset["rules"] if r["type"] == "required_status_checks")
    required = {check["context"] for check in rule["parameters"]["required_status_checks"]}
    jobs = set(workflow["jobs"])
    return jobs - required, required - jobs


def test_the_ruleset_requires_every_ci_job_and_nothing_else() -> None:
    ruleset = json.loads(RULESET.read_text())
    workflow = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())
    assert ruleset_gaps(ruleset, workflow) == (set(), set())


def test_the_ruleset_protects_main() -> None:
    ruleset = json.loads(RULESET.read_text())
    types = {rule["type"] for rule in ruleset["rules"]}
    assert {"deletion", "non_fast_forward", "pull_request", "required_status_checks"} <= types
    assert ruleset["enforcement"] == "active"
    assert ruleset["bypass_actors"] == []
    pull_request = next(r for r in ruleset["rules"] if r["type"] == "pull_request")
    assert pull_request["parameters"]["allowed_merge_methods"] == ["squash"]


def test_a_job_missing_from_the_ruleset_is_caught() -> None:
    ruleset = json.loads(RULESET.read_text())
    workflow = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())
    workflow["jobs"]["planted"] = {"runs-on": "ubuntu-latest"}
    assert ruleset_gaps(ruleset, workflow) == ({"planted"}, set())


def test_ci_also_runs_weekly_and_on_demand() -> None:
    # yaml.safe_load reads the `on:` key as True (YAML 1.1).
    triggers = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())[True]
    assert {"push", "pull_request", "schedule", "workflow_dispatch"} <= set(triggers)
    assert triggers["schedule"][0]["cron"]


def test_a_merge_repeats_ci_only_to_refill_the_caches() -> None:
    """The pull request tested the same files, because the ruleset wants an up-to-date branch
    (#614). Without that rule, every merge would have to run again."""
    triggers = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())[True]
    assert triggers["push"] == {
        "branches": ["main"],
        "paths": ["uv.lock", "pnpm-lock.yaml", ".github/workflows/**"],
    }
    assert triggers["pull_request"] is None  # every pull request, whatever it changes
    rules = {r["type"]: r.get("parameters", {}) for r in json.loads(RULESET.read_text())["rules"]}
    assert rules["required_status_checks"]["strict_required_status_checks_policy"] is True
    assert "push" not in yaml.safe_load((WORKFLOWS / "scorecard.yml").read_text())[True]


def test_pull_request_only_work_stays_off_other_runs() -> None:
    jobs = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]
    assert jobs["changes"]["if"] == "github.event_name == 'pull_request'"
    guide = yaml.safe_load((WORKFLOWS / "pr-guide.yml").read_text())["jobs"]["guide"]
    assert "github.event.workflow_run.event == 'pull_request'" in guide["if"]


def test_the_browser_run_by_hand_repeats_no_check_and_stands_in_for_none() -> None:
    """Issue 782. A second run of a required name on the same commit could hide a red one."""
    text = (WORKFLOWS / "browsers.yml").read_text()
    workflow = yaml.safe_load(text)
    assert set(workflow[True]) == {"workflow_dispatch"}
    required = set(yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"])
    assert set(workflow["jobs"]) == {"every-test"}
    assert not required & set(workflow["jobs"])
    job = workflow["jobs"]["every-test"]
    assert job["strategy"]["matrix"]["browser"] == ["webkit", "firefox"]
    (tests,) = [s for s in job["steps"] if "playwright test" in s.get("run", "")]
    assert tests["env"]["E2E_ALL"] == "1"


def test_jobs_of_seconds_run_on_the_smallest_machine() -> None:
    jobs = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]
    guide = yaml.safe_load((WORKFLOWS / "pr-guide.yml").read_text())["jobs"]["guide"]
    small = [jobs["changes"], jobs["secrets"], guide]
    assert [job["runs-on"] for job in small] == ["ubuntu-slim"] * 3
    assert all(job["timeout-minutes"] <= 15 for job in small)  # that machine's own limit


def test_the_secret_scan_is_pinned_verified_and_redacted() -> None:
    job = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]["secrets"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", job["env"]["GITLEAKS_VERSION"])
    assert re.fullmatch(r"[0-9a-f]{64}", job["env"]["GITLEAKS_SHA256"])
    run = "\n".join(step.get("run", "") for step in job["steps"])
    assert "sha256sum --check --strict" in run
    assert "--redact" in run
    assert job["steps"][0]["with"]["fetch-depth"] == 0


def test_procrastinate_bumps_are_guarded_by_the_queue_migration_test() -> None:
    # The owner lifted the Dependabot ignore on 2026-11-23. A bump that ships queue SQL still needs
    # a vendored, reviewed migration (#122, #123): tests/db/test_queue_migrations.py fails it.
    config = yaml.safe_load((WORKFLOWS.parent / "dependabot.yml").read_text())
    uv = next(u for u in config["updates"] if u["package-ecosystem"] == "uv")
    assert {"dependency-name": "procrastinate"} not in uv.get("ignore", [])
    guard = WORKFLOWS.parents[1] / "apps" / "api" / "tests" / "db" / "test_queue_migrations.py"
    assert "def test_the_installed_procrastinate_ships_no_queue_migration" in guard.read_text()


def test_dependabot_bumps_opentofu_providers_in_one_pull_request() -> None:
    # Per-directory pull requests left modules and the lock file out of step (#125-#127).
    config = yaml.safe_load((WORKFLOWS.parent / "dependabot.yml").read_text())
    tofu = next(u for u in config["updates"] if u["package-ecosystem"] == "opentofu")
    assert tofu["groups"]["opentofu-providers"]["patterns"] == ["*"]


def _minor(version: str) -> tuple[int, int]:
    major, minor = version.split(".")[:2]
    return int(major), int(minor)


def test_the_newest_python_runs_weekly_and_never_blocks() -> None:
    """#266: a break on the newest CPython shows up on the Monday run, not on the upgrade day.

    The owner chose weekly and non-blocking (2026-11-23): its own workflow, never triggered by a
    pull request or a push and never a required check, so it costs no minutes there and a failure
    never stops a merge.
    """
    workflow = yaml.safe_load((WORKFLOWS / "python-newest.yml").read_text())
    triggers = workflow[True]  # PyYAML reads the bare key `on` as the boolean True
    assert set(triggers) == {"schedule", "workflow_dispatch"}
    newest = workflow["jobs"]["python-newest"]
    current = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]["python"]

    def setup(job: dict[str, Any]) -> dict[str, Any]:
        steps = job["steps"]
        return next(s for s in steps if s.get("uses", "").startswith("astral-sh/setup-uv@"))

    assert _minor(setup(newest)["with"]["python-version"]) > _minor(
        setup(current)["with"]["python-version"]
    )
    assert newest["services"] == current["services"]  # the database tests run, never skip
    assert newest["env"] == current["env"]
    runs = [s.get("run", "") for s in newest["steps"]]
    assert "uv run pytest -q" in runs
    assert any(r.startswith("uv sync") and "--locked" in r for r in runs)
    ruleset = json.loads(RULESET.read_text())
    required = next(r for r in ruleset["rules"] if r["type"] == "required_status_checks")
    contexts = {c["context"] for c in required["parameters"]["required_status_checks"]}
    assert "python-newest" not in contexts


def test_dependabot_keeps_python_on_3_13_and_postgres_on_18() -> None:
    # Python and PostgreSQL majors and minors are planned upgrades of every image, CI job and
    # the RDS engine together; Dependabot proposes only patches (3.13.x, 18.x).
    config = yaml.safe_load((WORKFLOWS.parent / "dependabot.yml").read_text())
    by_ecosystem = {u["package-ecosystem"]: u for u in config["updates"]}
    docker_ignores = {i["dependency-name"]: i for i in by_ecosystem["docker"]["ignore"]}
    assert set(docker_ignores["python"]["update-types"]) == {
        "version-update:semver-major",
        "version-update:semver-minor",
    }
    compose_ignores = {i["dependency-name"]: i for i in by_ecosystem["docker-compose"]["ignore"]}
    assert compose_ignores["postgres"]["update-types"] == ["version-update:semver-major"]


PYTHON = "3.13"


def test_python_is_one_minor_everywhere() -> None:
    """Runtimes, tools, CI, both image bases and the scanner lock move together (#298)."""
    root = WORKFLOWS.parents[1]
    tomls = [
        root / "pyproject.toml",
        *root.glob("*/*/pyproject.toml"),
        root / "scanner" / "pyproject.toml",
    ]
    for path in tomls:
        project = tomllib.loads(path.read_text()).get("project", {})
        if "requires-python" in project:
            assert project["requires-python"] == f">={PYTHON}", path
    tools = tomllib.loads((root / "pyproject.toml").read_text())["tool"]
    assert tools["ruff"]["target-version"] == "py" + PYTHON.replace(".", "")
    assert tools["mypy"]["python_version"] == PYTHON
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())  # python-newest.yml runs ahead
    versions = {
        step["with"]["python-version"]
        for job in ci["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("astral-sh/setup-uv@")
        and "python-version" in step.get("with", {})
    }
    assert versions == {PYTHON}
    bases = {
        line.split()[1]
        for name in ("apps/Dockerfile", "scanner/Dockerfile")
        for line in (root / name).read_text().splitlines()
        if line.startswith("FROM python:")
    }
    assert len(bases) == 1, bases  # one tag and digest for the API, worker and scanner images
    tag, digest = next(iter(bases)).split("@sha256:")
    assert re.fullmatch(rf"python:{re.escape(PYTHON)}\.\d+-slim-trixie", tag) and len(digest) == 64
    for lock in (
        "scanner/requirements.txt",
        "scanner/build-requirements.txt",
        "apps/build-requirements.txt",
    ):
        header = (root / lock).read_text().splitlines()[1]
        assert f"--python-version {PYTHON} " in header, lock


def test_every_workspace_app_is_typed_and_tested_in_ci() -> None:
    """CI runs `uv run mypy` and pytest, which read pyproject: each app under apps/ is
    in the workspace, its sources in mypy's files and its tests in pytest's paths (ADR-017)."""
    root = WORKFLOWS.parents[1]
    config = tomllib.loads((root / "pyproject.toml").read_text())
    members = set(config["tool"]["uv"]["workspace"]["members"])
    files = set(config["tool"]["mypy"]["files"])
    testpaths = set(config["tool"]["pytest"]["ini_options"]["testpaths"])
    apps = {p.parent.relative_to(root).as_posix() for p in root.glob("apps/*/pyproject.toml")}
    assert "apps/operator" in apps and apps <= members
    assert {f"{a}/src" for a in apps} <= files
    assert {f"{a}/tests" for a in apps} <= testpaths
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())
    python = [
        line.strip()
        for s in ci["jobs"]["python"]["steps"]
        for line in s.get("run", "").splitlines()
    ]
    assert "uv run mypy" in python
    # Two runs that together select every test: the second holds what must run alone (#590).
    assert [line for line in python if "pytest" in line] == [
        'uv run pytest -q -n auto --dist loadfile -m "not cluster_roles" --cov --cov-report=',
        "uv run pytest -q -m cluster_roles --cov --cov-append --cov-report=term:skip-covered"
        " --cov-fail-under=96",
    ]


def test_coverage_counts_every_python_package_and_leaves_nothing_out() -> None:
    """The minimum means something only if the count is complete (#613)."""
    root = WORKFLOWS.parents[1]
    coverage = tomllib.loads((root / "pyproject.toml").read_text())["tool"]["coverage"]
    packages = {p.parent.name for p in root.glob("*/*/src/atesta_*/__init__.py")}
    assert set(coverage["run"]["source_pkgs"]) == packages | {"atesta_scanner"}
    assert set(coverage) == {"run"} and set(coverage["run"]) == {"core", "source_pkgs"}
    for app, extra in (("web", ["../../packages/ui/src/**/*.{ts,tsx}"]), ("operator-web", [])):
        config = (root / "apps" / app / "vitest.config.ts").read_text()
        block = config[config.index("coverage: {") :]
        included = ", ".join(f'"{g}"' for g in ["src/**/*.{ts,tsx}", *extra])
        assert f"include: [{included}]" in block, app
        assert 'exclude: ["**/*.d.ts"]' in block, app
        assert "thresholds: {" in block, app


def test_every_web_app_is_checked_built_and_tested_in_ci() -> None:
    """Each app of the pnpm workspace (ADR-017: the console and the operator portal) is typed,
    linted, tested, built and licence-checked in the web job, and its e2e suite runs (#487)."""
    root = WORKFLOWS.parents[1]
    workspace = yaml.safe_load((root / "pnpm-workspace.yaml").read_text())["packages"]
    apps = [p for p in workspace if p.startswith("apps/")]
    assert apps == ["apps/web", "apps/operator-web"]
    jobs = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]

    def runs(job: str, app: str) -> set[str]:
        default = jobs[job].get("defaults", {}).get("run", {}).get("working-directory")
        return {
            s["run"].strip()
            for s in jobs[job]["steps"]
            if "run" in s and s.get("working-directory", default) == app
        }

    for app in apps:
        web = runs("web", app)
        for command in ("typecheck", "lint", "test --coverage", "build", "check-licenses"):
            assert f"pnpm {command}" in web, (app, command)
        assert "pnpm build" in runs("e2e", app), app
    # The portal is a staff tool in Chromium; customers use any browser (#617).
    playwright = "pnpm exec playwright test --trace off"
    assert f"{playwright} --project=chromium" in runs("e2e", "apps/web")
    # Firefox runs in a job that was short, so neither browser makes its job the longest (#653).
    assert f"{playwright} --project=webkit" in runs("web", "apps/web")
    assert f"{playwright} --project=firefox" in runs("images", "apps/web")
    for job in ("web", "images", "e2e"):  # a failure leaves a picture of the page (#652)
        kept = [s for s in jobs[job]["steps"] if "upload-artifact" in s.get("uses", "")]
        assert [(s["if"], s["with"]["path"]) for s in kept] == [
            ("failure()", "apps/*/test-results/")
        ], job
    assert playwright in runs("e2e", "apps/operator-web")
    assert "node scripts/check-bundles.ts ../web/out out" in runs("web", "apps/operator-web")


@pytest.mark.parametrize(
    ("codes", "tries", "result"),
    [
        ("0", 1, "0"),  # it worked
        ("1", 1, "1"),  # a failure is not tried again: it fails the job, with its log
        ("124 0", 2, "0"),  # it hung once (#657)
        ("124 137", 2, "137"),  # it hung twice
    ],
)
def test_only_a_download_that_hangs_gets_a_second_try(
    tmp_path: Path, codes: str, tries: int, result: str
) -> None:
    steps = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]["web"]["steps"]
    (step,) = [s for s in steps if s.get("name") == "Start installing Safari's engine"]
    # Stands in for the `timeout` that runs the installer: each call ends with the next code.
    (tmp_path / "codes").write_text(codes.replace(" ", "\n") + "\n")
    fakes = {
        "timeout": 'echo "try $*"; c=$(head -1 "$RUNNER_TEMP/codes"); '
        'sed -i 1d "$RUNNER_TEMP/codes"; exit "$c"',
        "sudo": "exit 1",
        "pgrep": "exit 1",
    }
    for name, body in fakes.items():
        (tmp_path / name).write_text(f"#!/bin/bash\n{body}\n")
        (tmp_path / name).chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path)}
    script = step["run"] + "\nwait\n"
    subprocess.run(["/bin/bash", "-eo", "pipefail", "-c", script], env=env, check=True)  # noqa: S603
    log = (tmp_path / "webkit.log").read_text()
    assert log.count("playwright install --with-deps webkit") == tries
    assert (tmp_path / "webkit.exit").read_text().strip() == result


def scanner_reach() -> dict[str, Any]:
    steps = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())["jobs"]["scanner"]["steps"]
    return next(s for s in steps if s.get("id") == "reach")


def outside_the_filter(dockerfile: str, inputs: str) -> list[str]:
    """Paths the Dockerfile copies from the repository that the filter would not notice."""
    copied = [
        source
        for line in dockerfile.splitlines()
        if line.startswith(("COPY ", "ADD ")) and "--from=" not in line
        for source in line.split()[1:-1]
        if not source.startswith("--")
    ]
    assert copied
    # A copied directory is matched by the files below it.
    return [c for c in copied if not re.search(inputs, c) and not re.search(inputs, f"{c}/x")]


def test_the_scanner_image_is_skipped_only_when_nothing_it_reads_changed() -> None:
    """#590: the filter knows every path the image is built from and checked with."""
    root = WORKFLOWS.parents[1]
    inputs = scanner_reach()["env"]["INPUTS"]
    dockerfile = (root / "scanner" / "Dockerfile").read_text()
    assert outside_the_filter(dockerfile, inputs) == []
    planted = dockerfile + "COPY catalog /opt/atesta/catalog\n"
    assert outside_the_filter(planted, inputs) == ["catalog"]
    for path in ("scanner/golden.sh", "scanner/tools/x.py", ".github/workflows/ci.yml"):
        assert re.search(inputs, path), path
    for path in ("apps/web/src/app/page.tsx", "docs/scanner/x.md", "catalog/controls.yaml"):
        assert not re.search(inputs, path), path


@pytest.mark.parametrize(
    ("event", "changed", "build"),
    [
        ("pull_request", "apps/web/x.ts", "false"),
        ("pull_request", "scanner/requirements.txt", "true"),
        ("push", "apps/web/x.ts", "true"),
        ("schedule", "apps/web/x.ts", "true"),
        ("workflow_dispatch", "apps/web/x.ts", "true"),
    ],
)
def test_the_scanner_filter_runs_as_written(
    tmp_path: Path, event: str, changed: str, build: str
) -> None:
    """The step's own script, on a real merge commit as GitHub checks one out."""

    def git(*args: str) -> None:
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.test")
        subprocess.run(["git", *identity, *args], cwd=tmp_path, check=True, capture_output=True)  # noqa: S603, S607

    git("init", "-q", "-b", "main")
    git("commit", "-q", "--allow-empty", "-m", "base")
    git("checkout", "-q", "-b", "change")
    file = tmp_path / changed
    file.parent.mkdir(parents=True)
    file.write_text("x")
    git("add", ".")
    git("commit", "-q", "-m", "change")
    git("checkout", "-q", "main")
    git("merge", "-q", "--no-ff", "-m", "merge", "change")
    step = scanner_reach()
    output = tmp_path / "output"
    env = {
        "PATH": os.environ["PATH"],
        "EVENT": event,
        "INPUTS": step["env"]["INPUTS"],
        "GITHUB_OUTPUT": str(output),
    }
    script = ["bash", "-eo", "pipefail", "-c", step["run"]]
    subprocess.run(script, cwd=tmp_path, env=env, check=True)  # noqa: S603
    assert output.read_text() == f"build={build}\n"


# What changes a role of the whole server: a role itself, or its membership in another role.
SERVER_ROLE = re.compile(r"\b(ALTER|CREATE|DROP) ROLE\b|\b(GRANT|REVOKE) \w+ (TO|FROM)\b")
RUNS_BESIDE_OTHERS = {
    "conftest.py",  # sets the login passwords under a lock
    "test_db_bootstrap_login.py",  # only roles it names at random
    "test_static_rules.py",  # writes the words to a file, never to a database
    "test_ci_workflow.py",  # this pattern
}


def unmarked_role_changes(tests: Path) -> list[str]:
    return sorted(
        p.name
        for p in tests.rglob("*.py")
        if p.name not in RUNS_BESIDE_OTHERS
        and SERVER_ROLE.search(p.read_text())
        and "pytestmark = pytest.mark.cluster_roles" not in p.read_text()
    )


def test_a_test_that_changes_a_server_role_runs_alone(tmp_path: Path) -> None:
    """Parallel workers share one Postgres server, and roles belong to the server (#590)."""
    root = WORKFLOWS.parents[1]
    assert [n for t in sorted(root.glob("apps/*/tests")) for n in unmarked_role_changes(t)] == []
    (tmp_path / "test_planted.py").write_text('SQL = "ALTER ROLE atesta_app BYPASSRLS"\n')
    assert unmarked_role_changes(tmp_path) == ["test_planted.py"]


def test_a_test_that_changes_a_server_role_is_refused_beside_other_workers() -> None:
    """The marker alone is easy to forget: `pytest -n 4` without the filter broke other tests at
    random, far from the cause (#769)."""
    root = WORKFLOWS.parents[1]
    marked = [p for p in root.glob("apps/*/tests/**/*.py") if "mark.cluster_roles" in p.read_text()]
    suite = root / "apps/api/tests"  # the guard is in its conftest
    guarded = [p for p in marked if p != Path(__file__)]
    assert guarded and all(p.is_relative_to(suite) for p in guarded)
    run = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", str(guarded[0])]
    env = {**os.environ, "PYTEST_XDIST_WORKER": "gw0", "PYTEST_XDIST_WORKER_COUNT": "2"}
    result = subprocess.run(run, cwd=root, env=env, capture_output=True, text=True)  # noqa: S603
    assert result.returncode == 1, result.stdout
    assert '-m "not cluster_roles"' in result.stdout and "1 error" in result.stdout


def test_a_failed_browser_test_leaves_what_its_page_showed_in_the_log(tmp_path: Path) -> None:
    """A failure seen once in CI is explained only by what the run left behind (#652, #644)."""
    kept = []
    for name in ("ci.yml", "browsers.yml"):
        for job, spec in yaml.safe_load((WORKFLOWS / name).read_text())["jobs"].items():
            steps = spec["steps"]
            if any("playwright test" in s.get("run", "") for s in steps):
                shown = [s for s in steps if "error-context.md" in s.get("run", "")]
                assert [s["if"] for s in shown] == ["failure()"], f"{name}: {job}"
                kept.append(shown[0]["run"])
    assert len(kept) == 4 and len(set(kept)) == 1
    (tmp_path / "apps/web").mkdir(parents=True)
    page = tmp_path / "apps/operator-web/test-results/a-test/error-context.md"

    def log() -> str:
        script = ["bash", "-eo", "pipefail", "-c", kept[0]]
        return subprocess.run(  # noqa: S603
            script, cwd=tmp_path, check=True, capture_output=True, text=True
        ).stdout

    assert log() == ""  # a job that failed before its browser tests
    page.parent.mkdir(parents=True)
    page.write_text('- heading "Create your organization"\n')
    assert 'heading "Create your organization"' in log() and "a-test" in log()
