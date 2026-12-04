#!/usr/bin/env python3
"""Single source of truth for CFP scoring and formatting model types.

Model *types* are stable role names. Concrete provider/model bindings live only
here so scoring and formatting prompts never hard-code a model choice. Resolve
the live Harness capability catalog before scoring.
"""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any


RUBRIC_VERSION = "2026-12-04.1"
SCORING_PROMPT_VERSION = "1"
FORMATTING_PROMPT_VERSION = "1"

# Role -> model type variable. Prompts and workflow docs refer to the role.
MODEL_TYPE_VARIABLES: dict[str, str] = {
    "scoring": "reasoning-high",
    "formatting": "flash",
}

# Model type -> ordered bindings. The first binding is the required default.
# Equivalents are used only when the primary type is unavailable in the live
# catalog; the resolved plan records which binding was used.
MODEL_BINDINGS: dict[str, dict[str, Any]] = {
    "reasoning-high": {
        "preferred": {
            "provider_instance_id": "codex",
            "model": "api-glm-5.3",
            "options": {"reasoningEffort": "high"},
        },
        "equivalents": [
            {
                "provider_instance_id": "codex_frontier",
                "model": "gpt-6.1-sol",
                "options": {"reasoningEffort": "high"},
            },
            {
                "provider_instance_id": "claudeAgent",
                "model": "claude-opus-5-5",
                "options": {"effort": "high"},
            },
        ],
    },
    "flash": {
        "preferred": {
            "provider_instance_id": "codex",
            "model": "api-glm-5.3-flash",
            "options": {"reasoningEffort": "high"},
        },
        "equivalents": [],
    },
}


class ModelContractError(ValueError):
    """The live catalog cannot satisfy the pinned model-type contract."""


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def plan_hash(plan: dict[str, Any]) -> str:
    payload = {key: value for key, value in plan.items() if key != "plan_hash"}
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def _providers(capabilities: Any) -> list[dict[str, Any]]:
    if hasattr(capabilities, "read_text"):
        capabilities = json.loads(capabilities.read_text(encoding="utf-8"))
    if isinstance(capabilities, dict):
        providers = capabilities.get("providers", [])
    elif isinstance(capabilities, list):
        providers = capabilities
    else:
        raise ModelContractError("Capabilities must be a provider list or an object with a providers list.")
    if not isinstance(providers, list):
        raise ModelContractError("Capabilities providers must be a list.")
    return [provider for provider in providers if isinstance(provider, dict)]


def _catalog(capabilities: Any) -> dict[str, dict[str, dict[str, Any]]]:
    catalog: dict[str, dict[str, dict[str, Any]]] = {}
    for provider in _providers(capabilities):
        provider_id = str(provider.get("providerInstanceId", "")).strip()
        if not provider_id:
            continue
        models = provider.get("models", [])
        if not isinstance(models, list):
            continue
        catalog[provider_id] = {}
        for model in models:
            if not isinstance(model, dict):
                continue
            model_id = str(model.get("id", "")).strip()
            if model_id:
                catalog[provider_id][model_id] = model
    return catalog


def _option_allowed(model: dict[str, Any], option_id: str, value: Any) -> bool:
    options = model.get("options", [])
    if not isinstance(options, list):
        return False
    for option in options:
        if isinstance(option, dict) and str(option.get("id")) == option_id:
            values = option.get("values", [])
            return isinstance(values, list) and value in values
    return False


def _binding_available(catalog: dict[str, dict[str, dict[str, Any]]], binding: dict[str, Any]) -> bool:
    provider_id = str(binding["provider_instance_id"])
    model_id = str(binding["model"])
    model = catalog.get(provider_id, {}).get(model_id)
    if not model:
        return False
    options = binding.get("options", {})
    if not isinstance(options, dict):
        return False
    return all(_option_allowed(model, str(key), value) for key, value in options.items())


def _role_plan(role: str, capabilities: Any) -> dict[str, Any]:
    model_type = MODEL_TYPE_VARIABLES[role]
    binding_spec = MODEL_BINDINGS.get(model_type)
    if not isinstance(binding_spec, dict):
        raise ModelContractError(f"No bindings are defined for model type {model_type!r}.")
    catalog = _catalog(capabilities)
    candidates = [binding_spec["preferred"], *binding_spec.get("equivalents", [])]
    for index, binding in enumerate(candidates):
        if not isinstance(binding, dict):
            continue
        if _binding_available(catalog, binding):
            return {
                "role": role,
                "model_type": model_type,
                "provider_instance_id": binding["provider_instance_id"],
                "model": binding["model"],
                "options": deepcopy(binding.get("options", {})),
                "equivalent": index > 0,
            }
    wanted = ", ".join(
        f"{item['provider_instance_id']}/{item['model']}" for item in candidates if isinstance(item, dict)
    )
    raise ModelContractError(
        f"The {role} model type {model_type!r} is unavailable. Expected one of: {wanted}. "
        "Connect a provider that offers this type or update the model registry deliberately."
    )


def resolve_plan(capabilities: Any) -> dict[str, Any]:
    plan: dict[str, Any] = {
        "schema_version": 1,
        "roles": {role: _role_plan(role, capabilities) for role in ("scoring", "formatting")},
        "rubric_version": RUBRIC_VERSION,
        "prompt_versions": {
            "scoring": SCORING_PROMPT_VERSION,
            "formatting": FORMATTING_PROMPT_VERSION,
        },
    }
    plan["plan_hash"] = plan_hash(plan)
    return plan


def validate_plan(plan: Any) -> dict[str, Any]:
    if not isinstance(plan, dict):
        raise ModelContractError("The model plan must be an object.")
    if plan.get("schema_version") != 1:
        raise ModelContractError("Unsupported model plan schema version.")
    if plan.get("rubric_version") != RUBRIC_VERSION:
        raise ModelContractError(
            f"The scores use rubric {plan.get('rubric_version')!r}; this skill requires {RUBRIC_VERSION!r}."
        )
    prompt_versions = plan.get("prompt_versions", {})
    if not isinstance(prompt_versions, dict):
        raise ModelContractError("The model plan prompt_versions must be an object.")
    if prompt_versions.get("scoring") != SCORING_PROMPT_VERSION:
        raise ModelContractError("The scoring prompt version does not match this skill.")
    if prompt_versions.get("formatting") != FORMATTING_PROMPT_VERSION:
        raise ModelContractError("The formatting prompt version does not match this skill.")
    roles = plan.get("roles", {})
    if not isinstance(roles, dict):
        raise ModelContractError("The model plan roles must be an object.")
    for role, model_type in MODEL_TYPE_VARIABLES.items():
        entry = roles.get(role)
        if not isinstance(entry, dict):
            raise ModelContractError(f"The model plan is missing the {role} role.")
        if entry.get("model_type") != model_type:
            raise ModelContractError(f"The {role} role must use model type {model_type!r}.")
        candidates = [MODEL_BINDINGS[model_type]["preferred"], *MODEL_BINDINGS[model_type].get("equivalents", [])]
        matches = [
            candidate
            for candidate in candidates
            if isinstance(candidate, dict)
            and candidate.get("provider_instance_id") == entry.get("provider_instance_id")
            and candidate.get("model") == entry.get("model")
            and candidate.get("options", {}) == entry.get("options", {})
        ]
        if not matches:
            raise ModelContractError(
                f"The {role} role uses an unregistered binding "
                f"({entry.get('provider_instance_id')}/{entry.get('model')})."
            )
    if plan.get("plan_hash") != plan_hash(plan):
        raise ModelContractError("The model plan hash does not match its contents.")
    return plan


DEFAULT_CAPABILITIES: dict[str, Any] = {
    "providers": [
        {
            "providerInstanceId": "codex_frontier",
            "models": [
                {
                    "id": "gpt-6.1-sol",
                    "options": [
                        {
                            "id": "reasoningEffort",
                            "values": ["low", "medium", "high", "xhigh", "max", "ultra"],
                            "default": "low",
                        }
                    ],
                }
            ],
        },
        {
            "providerInstanceId": "codex",
            "models": [
                {
                    "id": "api-glm-5.3-flash",
                    "options": [{"id": "reasoningEffort", "values": ["low", "high", "xhigh"], "default": "high"}],
                },
                {
                    "id": "api-glm-5.3",
                    "options": [{"id": "reasoningEffort", "values": ["high"], "default": "high"}],
                },
            ],
        },
        {
            "providerInstanceId": "claudeAgent",
            "models": [
                {
                    "id": "claude-opus-5-5",
                    "options": [
                        {
                            "id": "effort",
                            "values": ["low", "medium", "high", "xhigh", "max", "ultrathink"],
                            "default": "medium",
                        }
                    ],
                }
            ],
        },
    ]
}


def default_plan() -> dict[str, Any]:
    return resolve_plan(DEFAULT_CAPABILITIES)


def delegation_target(plan: dict[str, Any], role: str) -> dict[str, Any]:
    validate_plan(plan)
    entry = plan["roles"][role]
    return {
        "providerInstanceId": entry["provider_instance_id"],
        "model": entry["model"],
        "options": [{"id": key, "value": value} for key, value in entry.get("options", {}).items()],
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capabilities", type=Path, help="JSON from the live capability catalog")
    parser.add_argument("--role", choices=["scoring", "formatting"], help="Print only one delegation target")
    args = parser.parse_args(argv)
    try:
        capabilities = (
            json.loads(args.capabilities.read_text(encoding="utf-8")) if args.capabilities else DEFAULT_CAPABILITIES
        )
        plan = resolve_plan(capabilities)
        if args.role:
            print(json.dumps(delegation_target(plan, args.role), indent=2, sort_keys=True))
        else:
            print(json.dumps(plan, indent=2, sort_keys=True))
        return 0
    except (ModelContractError, OSError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
