#!/usr/bin/env python3
"""
AI Multi-Agent Software Workflow
A1 Project Manager -> A2 Developer -> A3 QA -> fix High bugs -> final documentation.

Prerequisites:
  - Python 3.10+
  - Git repository for your application
  - OpenAI Codex CLI installed and authenticated (`codex login`)

Example:
  python ai_dev_workflow.py --project /path/to/project --docs docs/design
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


def run_agent(project: Path, prompt: str, label: str) -> str:
    """Run Codex with write access limited to the project workspace."""
    cmd = [
        "codex", "exec",
        "--cd", str(project),
        "--sandbox", "workspace-write",
        "--ask-for-approval", "never",
        prompt,
    ]
    print(f"\n{'=' * 16} {label} {'=' * 16}", flush=True)
    result = subprocess.run(cmd, text=True, capture_output=True)
    if result.stdout:
        print(result.stdout[-12000:], flush=True)
    if result.stderr:
        print(result.stderr[-5000:], file=sys.stderr, flush=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"{label} failed (exit={result.returncode}). "
            "Workflow stopped; inspect the output above."
        )
    return result.stdout


def read_json(path: Path, description: str) -> dict[str, Any]:
    if not path.exists():
        raise RuntimeError(f"{description} was not created: {path}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"{description} is invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise RuntimeError(f"{description} must be a JSON object.")
    return value


def git_preflight(project: Path, allow_dirty: bool) -> None:
    if shutil.which("git") is None:
        raise RuntimeError("Git was not found. Install Git first.")
    check = subprocess.run(
        ["git", "-C", str(project), "rev-parse", "--is-inside-work-tree"],
        capture_output=True, text=True,
    )
    if check.returncode != 0:
        raise RuntimeError(
            "Project is not a Git repository. Initialize Git and commit a baseline first."
        )
    status = subprocess.run(
        ["git", "-C", str(project), "status", "--porcelain"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    if status and not allow_dirty:
        raise RuntimeError(
            "Git working tree is not clean. Commit/stash changes first, or use "
            "--allow-dirty if you accept the risk."
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run A1 Project Manager, A2 Developer and A3 QA."
    )
    parser.add_argument("--project", required=True, help="Root folder of the source-code Git repository")
    parser.add_argument("--docs", required=True, help="Design-document folder, relative to project root")
    parser.add_argument("--max-cycles", type=int, default=5, help="Maximum fix/retest cycles (default: 5)")
    parser.add_argument("--allow-dirty", action="store_true", help="Allow uncommitted changes at startup")
    args = parser.parse_args()

    project = Path(args.project).expanduser().resolve()
    docs = (project / args.docs).resolve()

    if not project.is_dir():
        raise RuntimeError(f"Project folder does not exist: {project}")
    if not docs.is_dir() or (docs != project and project not in docs.parents):
        raise RuntimeError("--docs must be an existing directory inside --project.")
    if args.max_cycles < 1:
        raise RuntimeError("--max-cycles must be at least 1.")
    if shutil.which("codex") is None:
        raise RuntimeError("Codex CLI not found. Install it and ensure `codex` is on PATH.")

    git_preflight(project, args.allow_dirty)

    work = project / ".ai-workflow"
    work.mkdir(exist_ok=True)
    tasks_path = work / "tasks.json"
    plan_path = work / "plan.md"
    qa_path = work / "qa_report.json"
    history_path = work / "run_history.json"
    final_docs = work / "final-documentation"
    final_docs.mkdir(exist_ok=True)

    # Keep previous reports rather than silently overwriting them.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for report in (tasks_path, plan_path, qa_path):
        if report.exists():
            report.rename(report.with_name(f"{report.stem}.previous.{stamp}{report.suffix}"))

    # A1: analyze requirements and create a dependency-aware work plan.
    a1_prompt = f"""
ROLE: A1 - SENIOR PROJECT MANAGER AND SYSTEM ANALYST.

Analyze ALL relevant files in this documentation folder: {docs}
Inspect the repository structure and existing implementation for context.
Do not modify application source code.

Create:
1) .ai-workflow/plan.md with scope, assumptions, architecture summary, modules,
   milestones, task dependencies, risks, implementation order and definition of done.
2) .ai-workflow/tasks.json as valid JSON with this structure:
{{
  "project_summary": "string",
  "assumptions": ["..."],
  "tasks": [
    {{
      "id": "TASK-001",
      "title": "string",
      "description": "specific implementation instructions",
      "module": "string",
      "dependencies": [],
      "acceptance_criteria": ["observable, testable criteria"],
      "test_scenarios": ["positive, negative and boundary cases"],
      "priority": "Critical|High|Medium|Low",
      "status": "pending"
    }}
  ]
}}
Rules:
- Break work into small, independently verifiable tasks.
- Include database, migration, API, UI, security, logging and documentation work as required.
- Dependencies must reference valid task IDs. Arrange tasks in dependency order.
- Do not invent requirements. Record uncertainties as assumptions/blockers.
- Do not implement code.
- tasks.json must be raw valid JSON, without Markdown fences.
"""
    run_agent(project, a1_prompt, "A1 - PROJECT MANAGER")

    plan = read_json(tasks_path, "A1 task plan")
    tasks = plan.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise RuntimeError("A1 produced no tasks in .ai-workflow/tasks.json.")
    for index, task in enumerate(tasks):
        if not isinstance(task, dict) or not task.get("id") or not task.get("title"):
            raise RuntimeError(f"Task at index {index} must have id and title.")

    # A2: implement tasks one by one.
    for task in tasks:
        prompt = f"""
ROLE: A2 - SENIOR SOFTWARE DEVELOPER.

Implement ONLY this task:
{json.dumps(task, ensure_ascii=False, indent=2)}

Read the original design documents under {docs}, plus:
- .ai-workflow/plan.md
- .ai-workflow/tasks.json

Inspect existing code conventions before editing.
Requirements:
- Implement end-to-end, including validation, authorization, error handling,
  logging, migrations and tests where applicable.
- Preserve compatibility unless the specification requires a breaking change.
- Do not weaken security or modify unrelated code.
- Run relevant tests, linters and static checks available in this repository.
- Fix failures caused by your changes; never skip/delete tests to force success.
- Do not claim a test passed unless you actually ran it.
- Update .ai-workflow/implementation_report.md with changed files, decisions,
  commands run, actual results and known limitations.
- Clearly report blockers; do not claim blocked tasks are complete.
"""
        run_agent(project, prompt, f"A2 - IMPLEMENT {task['id']}")

    # A3: independent QA; repeat A2 fix and A3 retest while High bugs remain.
    high_count: int | None = None
    cycle = 0

    for cycle in range(1, args.max_cycles + 1):
        qa_prompt = f"""
ROLE: A3 - INDEPENDENT SENIOR QA / TEST ENGINEER.

Independently verify the implementation against:
- All analysis/design documents under {docs}
- .ai-workflow/plan.md and tasks.json
- .ai-workflow/implementation_report.md (if present)
- Actual source code and automated tests

Run relevant test suites. Check requirement coverage, business rules, data integrity,
API contracts, authorization, edge cases, error paths, transactions and end-to-end
data flow. Do not edit application source code. You may write QA artifacts only.

Write .ai-workflow/qa_report.json as valid JSON:
{{
  "cycle": {cycle},
  "overall_result": "PASS|FAIL",
  "tests_executed": [
    {{"command":"...", "result":"PASS|FAIL|NOT_RUN", "evidence":"actual output or reason"}}
  ],
  "bugs": [
    {{
      "id":"BUG-001",
      "severity":"High|Medium|Low",
      "task_id":"TASK-001",
      "title":"short description",
      "steps_to_reproduce":["..."],
      "expected":"...",
      "actual":"...",
      "evidence":"test output, log, file/line or reproducible observation",
      "suggested_fix":"..."
    }}
  ],
  "requirements_not_verified": ["..."],
  "regression_risks": ["..."]
}}

Severity:
- High: data loss/corruption, security/privacy exposure, core flow broken,
  critical requirement unmet or system crash.
- Medium: important function incorrect but workaround exists; non-critical data/flow issue.
- Low: minor UI/text/usability issue or low-impact edge case.
Be evidence-based. Do not invent bugs or mark untested behavior as passed.
If a test cannot run due to missing environment/dependency, mark NOT_RUN and explain why.
"""
        run_agent(project, qa_prompt, f"A3 - QA CYCLE {cycle}")

        qa = read_json(qa_path, "A3 QA report")
        bugs = qa.get("bugs")
        if not isinstance(bugs, list):
            raise RuntimeError("A3 qa_report.json must contain a bugs array.")

        high_bugs = [
            bug for bug in bugs
            if isinstance(bug, dict)
            and str(bug.get("severity", "")).strip().lower() == "high"
        ]
        high_count = len(high_bugs)
        print(f"\nQA cycle {cycle}: {high_count} High bug(s).", flush=True)

        if high_count == 0:
            break

        if cycle == args.max_cycles:
            print(
                f"STOP: {high_count} High bug(s) remain after {args.max_cycles} cycles. "
                "Final completion documentation will not be generated.",
                file=sys.stderr,
            )
            return 2

        fix_prompt = f"""
ROLE: A2 - SENIOR DEVELOPER / BUG FIXER.

Fix ONLY these High severity bugs from the latest QA report:
{json.dumps(high_bugs, ensure_ascii=False, indent=2)}

Read the full .ai-workflow/qa_report.json, task plan, original design documents
under {docs}, and affected source code.
- Fix root causes, not symptoms.
- Add regression tests for each fix.
- Do not downgrade severity, remove tests or edit the QA report.
- Run relevant tests and record actual commands/results in
  .ai-workflow/implementation_report.md.
- Preserve unrelated changes.
"""
        run_agent(project, fix_prompt, f"A2 - FIX HIGH BUGS AFTER CYCLE {cycle}")

    if high_count != 0:
        raise RuntimeError("Safety stop: High severity bugs remain.")

    # Final documentation only after QA has zero High bugs.
    final_prompt = f"""
ROLE: TECHNICAL WRITER AND SOLUTION ARCHITECT.

The latest QA report has zero High severity bugs. Read the design documents under {docs},
the codebase, plan.md, tasks.json, implementation_report.md and qa_report.json.

Create complete handover documentation in .ai-workflow/final-documentation/:
- README.md: overview, prerequisites and quick start.
- INSTALLATION.md: local/staging/production deployment steps.
- CONFIGURATION.md: environment variables and examples; never include secrets.
- ARCHITECTURE.md: components, module responsibilities and data flows.
- DATABASE.md: schema, relationships, migrations, indexes and seed/setup steps.
- API.md: endpoints, authentication, request/response examples and errors, if applicable.
- TESTING.md: test commands, results and limitations.
- OPERATIONS.md: logs, queues, scheduled jobs, backups, monitoring and troubleshooting.
- CHANGELOG.md: implemented tasks and material changes.
- TASK_TRACEABILITY.md: requirement -> task -> implementation files -> test evidence.

Do not invent commands, environment values or architecture facts. Mark anything requiring
confirmation by the deployment owner as TODO/PLACEHOLDER. Do not include secrets.
"""
    run_agent(project, final_prompt, "FINAL - DOCUMENTATION")

    final_qa = read_json(qa_path, "Final QA report")
    final_bugs = final_qa.get("bugs", [])
    medium = sum(
        1 for bug in final_bugs
        if isinstance(bug, dict)
        and str(bug.get("severity", "")).lower() == "medium"
    )
    low = sum(
        1 for bug in final_bugs
        if isinstance(bug, dict)
        and str(bug.get("severity", "")).lower() == "low"
    )
    history = {
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "task_ids": [task["id"] for task in tasks],
        "qa_cycles": cycle,
        "high_bugs_remaining": 0,
        "medium_bugs_remaining": medium,
        "low_bugs_remaining": low,
        "final_qa_result": final_qa.get("overall_result", "UNKNOWN"),
    }
    history_path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\nSUCCESS: workflow reached zero High severity bugs.")
    print(f"Workflow reports: {work}")
    print(f"Final documentation: {final_docs}")
    print(f"Remaining bugs: Medium={medium}, Low={low}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
