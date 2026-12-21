"""The end-to-end build pipeline: plan -> scaffold service -> scaffold deployment -> audit.

Everything runs in-process and synchronously. The output is a set of files returned
in the response; nothing is written to disk or pushed anywhere.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from synapse_x.audit import audit_code
from synapse_x.llm import LLMClient
from synapse_x.planning import plan_system
from synapse_x.runlog import Level, RunLog
from synapse_x.scaffold import app_name_from_prompt, generate_deployment, generate_service


def run_pipeline(prompt: str, log: RunLog, llm: LLMClient | None = None) -> dict[str, Any]:
    """Run every stage the plan asks for and return a JSON-serialisable report."""
    started = time.perf_counter()
    plan = plan_system(prompt, llm)
    log.record("parent_agent", "plan_complete", {"engine": plan.engine, "tasks": len(plan.task_graph)})

    files: dict[str, str] = {}
    dev: dict[str, Any] = {"agent": "dev_agent", "skipped": True}
    if plan.spawning_plan.dev_agent:
        service = generate_service(plan)
        files.update(service.files)
        dev = {
            "agent": "dev_agent",
            "service_code": service.files["main.py"],
            "route_definitions": [r.model_dump() for r in service.route_definitions],
            "status": {
                "success": True,
                "files_generated": len(service.files),
                "endpoints_created": len(service.route_definitions),
            },
        }
        log.record("dev_agent", "service_generated", {"endpoints": len(service.route_definitions)})

    devops: dict[str, Any] = {"agent": "devops_agent", "skipped": True}
    if plan.spawning_plan.devops_agent:
        deployment = generate_deployment(app_name_from_prompt(plan.prompt))
        files.update(deployment.files)
        devops = {
            "agent": "devops_agent",
            "dockerfile": deployment.files["Dockerfile"],
            "deployment_script": deployment.files["deploy.sh"],
            "ci_config": deployment.files[".github/workflows/ci.yml"],
            "infra_metadata": {
                "container_runtime": deployment.container_runtime,
                "ci_provider": deployment.ci_provider,
                "exposed_port": deployment.exposed_port,
                "health_endpoint": deployment.health_endpoint,
            },
            "status": {"success": True, "files_generated": len(deployment.files)},
        }
        log.record("devops_agent", "deployment_generated", {"files": len(deployment.files)})

    doctor: dict[str, Any] = {"agent": "doctor_agent", "skipped": True}
    if plan.spawning_plan.doctor_agent and "main.py" in files:
        audit = audit_code(files["main.py"])
        if audit.healed_code is not None:
            files["main.py"] = audit.healed_code
        doctor = {
            "agent": "doctor_agent",
            "issues_detected": [i.model_dump() for i in audit.issues],
            "healed_code": audit.healed_code,
            "improvement_summary": [f"Fixed {i}" for i in audit.fixed]
            + [f"Advisory {i} (no automatic fix)" for i in audit.advisory]
            + audit.notes,
            "stats": {
                "issues_found": len(audit.issues),
                "issues_healed": len(audit.fixed),
                "advisory_only": len(audit.advisory),
            },
        }
        level: Level = "warning" if audit.advisory else "info"
        log.record("doctor_agent", "audit_complete", {"issues": len(audit.issues), "fixed": len(audit.fixed)}, level)

    duration = time.perf_counter() - started
    log.record("orchestrator", "pipeline_complete", {"duration_seconds": round(duration, 4)})
    return {
        "prompt": plan.prompt,
        "duration_seconds": round(duration, 4),
        "stages": {
            "1_parent_analysis": {**plan.model_dump(), "metadata": {"engine": plan.engine}},
            "2_dev_agent": dev,
            "3_devops_agent": devops,
            "4_doctor_healing": doctor,
        },
        "files": files,
        "logs": [e.model_dump() for e in log.query(limit=30)],
        "metadata": {"completed_at": datetime.now(UTC).isoformat(), "engine": plan.engine},
    }
