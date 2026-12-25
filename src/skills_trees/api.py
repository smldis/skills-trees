from __future__ import annotations

from collections.abc import Iterable

from .discovery import SkillParser, SkillScanner, SkillValidator
from .errors import SkillsTreesError
from .logging import EventRecorder, LogEvent
from .models.common import RuntimeConfig
from .models.discovery import AgentContextResult, AgentContextSource, DiscoveryResult
from .models.validation import ValidationMessage, ValidationResult
from .utils.files import default_log_file
from .utils.serialization import build_agent_context_block, format_agent_context_text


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
    scanner = SkillScanner()
    paths = scanner.scan(config.skills_root)
    parser = SkillParser(config.skills_root)
    tree = parser.build_tree([parser.parse_node(path, None) for path in paths])
    ordered = tree.iter_preorder()
    valid_nodes = [node.slug for node in ordered if node.is_valid]
    invalid_nodes = [node.slug for node in ordered if not node.is_valid]
    recorder.record(LogEvent("skills.discovery.completed", "Discovery completed", {"valid": len(valid_nodes)}))
    return DiscoveryResult(config.skills_root, tree, valid_nodes, invalid_nodes, recorder.events())


def validate_skills(discovery: DiscoveryResult, config: RuntimeConfig) -> ValidationResult:
    """Report validation results from a discovery snapshot."""
    recorder = _recorder(config)
    recorder.record(LogEvent("skills.validation.started", "Validation started"))
    validator = SkillValidator()
    result = validator.build_result(discovery.tree)
    for message in result.messages:
        if message.level == "error":
            recorder.record(LogEvent("skills.validation.failed", message.message, {"code": message.code}))
    recorder.record(LogEvent("skills.validation.completed", "Validation completed", {"errors": len(result.invalid_nodes)}))
    result.logs = recorder.events()
    return result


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
    blocks = []
    sources: list[AgentContextSource] = []
    messages: list[ValidationMessage] = []
    validation_lines = []
    # Scope-eligible slugs map to the first invalid skill in their branch, if any.
    eligible: dict[str | None, str | None] = {None: None}
    for node in discovery.tree.iter_preorder():
        if node.parent_slug not in eligible or not node._scopes_known:
            continue
        if node.metadata.scopes and selected_scopes.isdisjoint(node.metadata.scopes):
            continue
        invalid_ancestor = eligible[node.parent_slug]
        eligible[node.slug] = invalid_ancestor or (None if node.is_valid else node.slug)

        node_messages = list(node.validation_messages)
        if node.is_valid and invalid_ancestor is not None:
            node_messages.append(ValidationMessage(
                "error", "invalid_ancestor", f"Requires skill `{invalid_ancestor}`, which failed validation.", node.path
            ))
        elif node.is_valid:
            blocks.append(build_agent_context_block(node, instructions=instructions))
            source_type = "skill_md" if instructions else node.metadata_source or "skill_md"
            source_path = node.skill_md_path
            if source_type == "skill_yaml" and node.skill_yaml_path is not None:
                source_path = node.skill_yaml_path
            sources.append(AgentContextSource(slug=node.slug, source_type=source_type, source_path=source_path))
        for message in node_messages:
            messages.append(message)
            path_str = str(message.path) if message.path is not None else node.slug
            validation_lines.append(f"- {message.level}: `{path_str}` -> {message.message}")
    context = format_agent_context_text(blocks, validation_lines)
    recorder.record(LogEvent("skills.context.generated", "Agent context generated", {"skills": len(blocks)}))
    return AgentContextResult(context=context, sources=sources, messages=messages, logs=recorder.events())
