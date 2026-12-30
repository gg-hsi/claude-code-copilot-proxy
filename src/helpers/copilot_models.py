"""Discover GitHub Copilot and NVIDIA models and sync them into copilot-config.yaml and Claude Code's model picker."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from helpers.proxy_common import (CONFIG_FILE, ScriptError, claude_dir, line_ending, load_env_file, read_text,
                                  request, unique_suffix, write_text_safely)

MODELS_URL = "https://api.githubcopilot.com/models"
NVIDIA_MODELS_URL = "https://integrate.api.nvidia.com/v1/models"
COPILOT_PROVIDER = "github_copilot"
NVIDIA_PROVIDER = "nvidia_nim"
# NVIDIA's catalog also lists embedding, guard and other models that are not chat models. Matched by name.
NVIDIA_NON_CHAT = ("embed", "guard", "detector", "clip", "gliner", "retriever", "rerank", "reward", "calibration",
                   "riva")
_NAME_RE = re.compile(r"^\s*(?:-\s+)?model_name:\s*(\S+)\s*$")
_MODEL_RE = re.compile(r"^\s*model:\s*([A-Za-z_]+)/")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def read_token() -> str:
    path = Path.home() / ".config" / "litellm" / "github_copilot" / "access-token"
    if not path.exists():
        raise ScriptError(f"GitHub Copilot token not found at {path}. Run 'make start' first to authenticate with GitHub.")
    token = path.read_text(encoding="utf-8").strip()
    if not token:
        raise ScriptError(f"GitHub Copilot token file exists but is empty: {path}")
    return token


def fetch_models(enabled_only: bool = False) -> list[dict]:
    body = request(MODELS_URL, headers={"Authorization": f"Bearer {read_token()}"})
    models = [m for m in json.loads(body).get("data") or [] if (m.get("capabilities") or {}).get("type") == "chat"]
    if enabled_only:
        models = [m for m in models if not m.get("policy") or m["policy"].get("state") == "enabled"]
    return models


def fetch_nvidia_models() -> list[str] | None:
    """Chat model IDs from NVIDIA's catalog, or None when NVIDIA_NIM_API_KEY is not set in .env."""
    key = load_env_file().get("NVIDIA_NIM_API_KEY", "").strip()
    if not key:
        return None
    body = request(NVIDIA_MODELS_URL, headers={"Authorization": f"Bearer {key}"})
    ids = [str(m["id"]) for m in json.loads(body).get("data") or [] if m.get("id")]
    chat = list(dict.fromkeys(i for i in ids if not any(word in i.lower() for word in NVIDIA_NON_CHAT)))
    if not chat:
        raise ScriptError("NVIDIA returned no chat models; nothing was changed.")
    return chat


def model_ids(models: list[dict]) -> list[str]:
    ids = list(dict.fromkeys(str(m["id"]) for m in models if m.get("id")))
    if not ids:
        raise ScriptError("No GitHub Copilot chat models were returned; nothing was changed.")
    return ids


def format_listing(models: list[dict], enabled_only: bool) -> str:
    now = datetime.now().astimezone()
    offset = now.strftime("%z")
    lines = [
        "# GitHub Copilot Models Available",
        f"# Generated on {now:%Y-%m-%d %H:%M:%S} {offset[:3]}:{offset[3:]}",
        "# Usage: run 'make update-config-models', or copy desired models to copilot-config.yaml",
        "",
        "# Showing only enabled models" if enabled_only else "# Showing all models (enabled and unconfigured)",
        "",
        "model_list:",
    ]
    for model in models:
        limits = (model.get("capabilities") or {}).get("limits") or {}
        state = (model.get("policy") or {}).get("state") or "enabled"
        lines += [
            f"  - model_name: {model['id']}",
            "    litellm_params:",
            f"      model: github_copilot/{model['id']}",
            '      extra_headers: {"Editor-Version": "vscode/1.85.1", "copilot-integration-id": "vscode-chat"}',
            f"    # {model.get('name') or model['id']} ({model.get('vendor') or 'unknown'}) - {state}",
            f"    # Max tokens: {limits.get('max_output_tokens') or 'unknown'}, "
            f"Context: {limits.get('max_context_window_tokens') or 'unknown'}",
            "",
        ]
    lines += ["# To use these models:", "# 1. Run: make update-config-models",
              "# 2. Restart LiteLLM: make stop; make start", "# 3. Test with: make test"]
    return "\n".join(lines) + "\n"


def _model_names(lines: list[str]) -> list[str]:
    return [m.group(1).strip("\"'") for line in lines if (m := _NAME_RE.match(line))]


def _item_provider(lines: list[str]) -> str | None:
    """Provider prefix of an entry's model, e.g. 'github_copilot' for 'github_copilot/gpt-4o'."""
    return next((m.group(1) for line in lines if (m := _MODEL_RE.match(line))), None)


def _entry_lines(indent: str, provider: str, model_id: str) -> list[str]:
    if provider == COPILOT_PROVIDER:
        return [f"{indent}- litellm_params:", f"{indent}    extra_headers:",
                f"{indent}      Editor-Version: vscode/1.85.1",
                f"{indent}      copilot-integration-id: vscode-chat",
                f"{indent}    model: {provider}/{model_id}", f"{indent}  model_name: {model_id}"]
    return [f"{indent}- litellm_params:", f"{indent}    model: {provider}/{model_id}", f"{indent}  model_name: {model_id}"]


@dataclass
class ConfigSync:
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)
    backup: Path | None = None

    @property
    def changed(self) -> bool:
        return bool(self.added or self.removed)


def sync_config_text(text: str, ids: list[str], prune: bool,
                     provider: str = COPILOT_PROVIDER) -> tuple[str, ConfigSync]:
    """Add missing models of one provider to model_list (and drop its unlisted ones when pruning).

    Entries of other providers are left alone, so pruning Copilot never removes NVIDIA entries or the reverse.
    """
    for model_id in ids:
        if not _SAFE_ID_RE.match(model_id):
            raise ScriptError(f"Model ID '{model_id}' is not safe to write to YAML; the config was not changed.")
    eol = line_ending(text)
    ends_with_eol = text.endswith("\n")
    lines = re.split(r"\r?\n", text)
    if ends_with_eol:
        lines.pop()

    list_start = next((i for i, line in enumerate(lines) if re.match(r"^model_list:\s*(#.*)?$", line)), None)
    if list_start is None:
        raise ScriptError("A block-style model_list was not found; the config was not changed.")
    list_end = next((i for i in range(list_start + 1, len(lines)) if re.match(r"^[^\s#-]", lines[i])), len(lines))
    content_end = list_end
    while content_end > list_start + 1 and not lines[content_end - 1].strip():
        content_end -= 1

    indent = next((m.group(1) for i in range(list_start + 1, content_end) if (m := re.match(r"^(\s*)-\s", lines[i]))), None)
    if indent is None:
        raise ScriptError("model_list has no entries to use as a formatting reference; the config was not changed.")
    item_re = re.compile("^" + re.escape(indent) + r"-\s")
    starts = [i for i in range(list_start + 1, content_end) if item_re.match(lines[i])]
    items = []
    for k, start in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else content_end
        names = _model_names(lines[start:end])
        items.append((start, end, names[0] if names else None, _item_provider(lines[start:end])))

    existing = {name for _, _, name, item_provider in items if name and item_provider == provider}
    listed = set(ids)
    result = ConfigSync(added=[i for i in ids if i not in existing],
                        stale=[name for _, _, name, item_provider in items
                               if name and item_provider == provider and name not in listed])
    removed_items = [item for item in items if prune and item[3] == provider and item[2] in result.stale]
    result.removed = [name for _, _, name, _ in removed_items]
    if not result.changed:
        return text, result

    removed_lines = {i for start, end, _, _ in removed_items for i in range(start, end)}
    new_block = []
    for model_id in result.added:
        new_block += _entry_lines(indent, provider, model_id)
    updated = []
    for i in range(len(lines) + 1):
        if i == content_end:
            updated.extend(new_block)
        if i < len(lines) and i not in removed_lines:
            updated.append(lines[i])

    expected = [n for n in _model_names(lines) if n not in result.removed] + result.added
    if _model_names(updated) != expected:
        raise ScriptError("The updated model_list failed validation; the config was not changed.")
    return eol.join(updated) + (eol if ends_with_eol else ""), result


def update_config(ids: list[str], prune: bool = False, config_path: Path = CONFIG_FILE,
                  nvidia_ids: list[str] | None = None) -> ConfigSync:
    """Sync the Copilot IDs, and the NVIDIA IDs when given, into one write of the config file."""
    if not config_path.exists():
        raise ScriptError(f"Config file not found: {config_path}")
    config_path = config_path.resolve()
    original = read_text(config_path)
    updated, result = sync_config_text(original, ids, prune)
    if nvidia_ids is not None:
        updated, nvidia = sync_config_text(updated, nvidia_ids, prune, NVIDIA_PROVIDER)
        result.added += nvidia.added
        result.removed += nvidia.removed
        result.stale += nvidia.stale
    if result.changed:
        result.backup = config_path.with_name(f"{config_path.name}.modelconfig_backup.{unique_suffix()}")
        write_text_safely(config_path, updated, backup=result.backup, expected_original=original)
    return result


@dataclass
class PickerSync:
    path: Path
    count: int = 0
    removed: list[str] = field(default_factory=list)
    changed: bool = False
    backup: Path | None = None


def _picker_row(existing: dict | None, model_id: str, label: str) -> dict:
    """Keeps a row's custom label; only a missing or default label is replaced.

    Defaults are the bare model ID and the earlier '<id> (copilot)' label.
    """
    if existing is None:
        return {"model": model_id, "label": label}
    row = copy.deepcopy(existing)
    if row.get("label") in (None, model_id, f"{model_id} (copilot)"):
        row["label"] = label
    return row


def sync_picker_settings(settings: dict, ids: list[str], labels: dict[str, str] | None = None) -> list[str]:
    """Set modelPicker.options to ids (keeping existing row metadata); returns removed model IDs."""
    picker = settings.get("modelPicker")
    if picker is None:
        picker = {"replaceBuiltInOptions": True}
        settings["modelPicker"] = picker
    elif not isinstance(picker, dict):
        raise ScriptError("modelPicker must be a JSON object; settings were not changed.")
    options = picker.get("options")
    if options is not None and not isinstance(options, list):
        raise ScriptError("modelPicker.options must be a JSON array; settings were not changed.")

    existing: dict[str, dict] = {}
    for option in options or []:
        if isinstance(option, dict) and option.get("model") is not None:
            existing.setdefault(str(option["model"]), option)
    labels = labels or {}
    picker["options"] = [_picker_row(existing.get(i), i, labels.get(i, i)) for i in ids]
    return [name for name in existing if name not in set(ids)]


def update_picker(ids: list[str], labels: dict[str, str] | None = None) -> PickerSync:
    path = claude_dir() / "settings.json"
    result = PickerSync(path=path.resolve() if path.exists() else path, count=len(ids))
    original = None
    if result.path.exists():
        original = read_text(result.path)
        try:
            settings = json.loads(original)
        except json.JSONDecodeError as error:
            raise ScriptError(f"{result.path} is not valid JSON: {error}") from error
        if not isinstance(settings, dict):
            raise ScriptError(f"Claude Code settings must contain a JSON object: {result.path}")
    else:
        settings = {}

    before = json.dumps(settings)
    result.removed = sync_picker_settings(settings, ids, labels)
    if original is not None and json.dumps(settings) == before:
        return result
    result.changed = True
    if original is not None:
        result.backup = result.path.with_name(f"{result.path.name}.modelpicker_backup.{unique_suffix()}")
    write_text_safely(result.path, json.dumps(settings, indent=2, ensure_ascii=False) + "\n",
                      backup=result.backup, expected_original=original)
    return result
