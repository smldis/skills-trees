# skills-trees

Minimal workspace-local skills discovery, validation, and agent context generation.

## Rationale

`skills-trees` exists to make local skills packages visible and reliable without turning them into a large runtime orchestration system.

The package focuses on a narrow v1 boundary:

- discover skills from a workspace-local `.skills/` directory
- validate package structure and metadata
- represent hierarchical subskills as a tree
- generate agent-facing context so the agent can see available skills and their paths

The package does not try to own routing, prompt assembly, or script execution orchestration. The agent or host runtime can inspect package files directly and decide how to use them.

## Feature Summary

- Workspace-local discovery of skills and nested subskills
- Validation of `SKILL.md`, `skill.yaml`, and declared resource directories
- Path-based hierarchy model for skill nodes
- Agent-facing context generation from `skill.yaml`, YAML frontmatter, or plain Markdown
- Validation warnings and errors included in generated agent context
- CLI commands for `discover`, `validate`, and `context`
- Human-readable and JSON output modes

## CLI

```bash
skills-trees --help
skills-trees discover --workspace .
skills-trees validate --workspace .
skills-trees context --workspace .
```

Use `--json` on any command for machine-readable output.

The workspace must exist. The default `.skills/` directory can be absent, in which case discovery returns an empty tree. Use `--skills-root` to select an existing catalog directory. Skill slugs and the paths in plain-text context are relative to that directory. Discovery skips symlinked subdirectories and checks that declared scripts are files inside the skill's `scripts/` directory.

`validate` exits with status `1` for invalid skills. `context` includes visible valid skills and reports diagnostics for visible invalid ones. Invalid workspace or catalog paths produce a CLI error with status `2`. File logging is best-effort. If opening or writing the log fails, the operation still returns its in-memory events.

## Metadata and context

Each skill needs a UTF-8 `SKILL.md`. Add an optional `skill.yaml` or YAML frontmatter with a `name` matching the skill's directory and a `description`. When both are present, `skill.yaml` supplies the metadata and validation reports a warning. Malformed frontmatter is a validation error. With neither metadata source, the full `SKILL.md` supplies the context.

The frontmatter form supports the same metadata fields as `skill.yaml`. Use the Agent Skills reference validator if you need to verify upstream format conformance. [Agent Skills specification](https://agentskills.io/specification)

## Scopes

Use `scopes` in `skill.yaml` or frontmatter to make a skill available to selected contexts. `tags` are descriptive metadata.

```yaml
name: maina
description: Guide to Maina's project data.
tags: [project, reference]
scopes: [maina, maintenance]
```

The default context includes shared skills. A skill is shared when it and all its parents have empty or omitted scope lists. Each nonempty list in the parent chain needs at least one match among the selected scopes. For example, an unscoped child of `maina` is available under `maina` or `maintenance`. A child that also requires `reporting` is available when you choose `reporting` and either of those parent scopes.

```bash
skills-trees context --workspace . --scope maina,reporting
skills-trees context --workspace . --scope maina --scope reporting --instructions
```

Both forms select the same scopes. `--instructions` includes the Markdown body of each selected skill. A project skill can point to reusable data under its `references/` directory, which the agent can read as needed. Scope names match exactly and must be nonempty strings without leading or trailing whitespace or commas.

Context lists parents before children and includes each skill once. An invalid required parent blocks its descendants. When a skill's scope cannot be determined, context omits that branch and its diagnostics. `discover` and `validate` inspect the whole catalog.

## Python API

`discover_skills(config)` reads and validates the catalog. `validate_skills(discovery, config)` reports the captured diagnostics, and `generate_agent_context(discovery, config)` uses the captured content. Run discovery again to pick up file changes.

```python
context = generate_agent_context(discovery, config, scopes=["maina", "reporting"], instructions=True)
```
