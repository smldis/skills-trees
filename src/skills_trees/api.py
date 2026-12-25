from __future__ import annotations

from collections.abc import Iterable

from .catalog import load_catalog
from .context import build_context
from .errors import SkillsTreesError
from .logging import EventRecorder, LogEvent
from .models import AgentContextResult, DiscoveryResult, RuntimeConfig, ValidationResult
from .utils.files import default_log_file


def _recorder(config: RuntimeConfig) -> EventRecorder:
    return EventRecorder(
        config.log_file or default_log_file(config.workspace_root),
        create_parent=config.log_file is not None,
    )


def discover_skills(config: RuntimeConfig) -> DiscoveryResult:
    """Read and validate the skills tree as a snapshot."""
    try:
        workspace_exists = config.workspace_root.is_dir()
    except OSError as exc:
        raise SkillsTreesError(f"Could not inspect workspace `{config.workspace_root}`: {exc}") from exc
    if not workspace_exists:
        raise SkillsTreesError(f"Workspace `{config.workspace_root}` must be an existing directory.")

    recorder = _recorder(config)
    recorder.record(LogEvent("skills.discovery.started", "Discovery started"))
    tree = load_catalog(config.skills_root)
    nodes = tree.iter_preorder()
    valid = [node.slug for node in nodes if node.is_valid]
    invalid = [node.slug for node in nodes if not node.is_valid]
    recorder.record(LogEvent("skills.discovery.completed", "Discovery completed", {"valid": len(valid)}))
    return DiscoveryResult(config.skills_root, tree, valid, invalid, recorder.events())


def validate_skills(discovery: DiscoveryResult, config: RuntimeConfig) -> ValidationResult:
    """Report validation results from a discovery snapshot."""
    recorder = _recorder(config)
    recorder.record(LogEvent("skills.validation.started", "Validation started"))
    nodes = discovery.tree.iter_preorder()
    valid = [node.slug for node in nodes if node.is_valid]
    invalid = [node.slug for node in nodes if not node.is_valid]
    messages = [message for node in nodes for message in node.validation_messages]
    for message in messages:
        if message.level == "error":
            recorder.record(LogEvent("skills.validation.failed", message.message, {"code": message.code}))
    recorder.record(LogEvent("skills.validation.completed", "Validation completed", {"errors": len(invalid)}))
    return ValidationResult(valid, invalid, messages, recorder.events())


def generate_agent_context(
    discovery: DiscoveryResult,
    config: RuntimeConfig,
    *,
    scopes: Iterable[str] = (),
    instructions: bool = False,
) -> AgentContextResult:
    """Build context for shared skills and branches visible under the selected scopes."""
    recorder = _recorder(config)
    selected_scopes = {scopes} if isinstance(scopes, str) else set(scopes)
    result = build_context(discovery.tree, selected_scopes, instructions=instructions)
    recorder.record(LogEvent("skills.context.generated", "Agent context generated", {"skills": len(result.sources)}))
    result.logs = recorder.events()
    return result
