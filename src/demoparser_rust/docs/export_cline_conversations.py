#!/usr/bin/env python3
"""Portable Cline conversation Markdown exporter and dark local viewer.

Copy this single file anywhere and run it with Python 3. It reads Cline's
local VS Code globalStorage files and exports conversations into Markdown.

Default behavior when this file lives in ``docs/``:

    python export_cline_conversations.py

exports to:

    docs/cline-converstations/

Each conversation folder starts with the first LLM model id found for that
conversation, so model usage is visible directly in the exported names.

Each conversation is split into numbered per-task-segment files, with an
optional ``plans/`` subfolder for plan-mode responses, plus ``api_conversation.md``,
``metadata.json``, and an ``index.md``.

The script is read-only with respect to Cline's storage folder. It never edits
or deletes the original Cline files unless ``--delete-after-export`` is used.
"""

from __future__ import annotations

import argparse
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import textwrap
import urllib.parse
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# Easy-to-edit defaults
# ---------------------------------------------------------------------------

# Default Cline VS Code extension storage folder on Windows.
DEFAULT_CLINE_ROOT = (
    Path.home()
    / "AppData"
    / "Roaming"
    / "Code"
    / "User"
    / "globalStorage"
    / "saoudrizwan.claude-dev"
)

# If this file is placed in a docs folder, this becomes docs/cline-converstations.
# The misspelling is intentional to match the requested folder name.
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "cline-converstations"

# This file normally lives at <repo>/src/demoparser_rust/docs/export_cline_conversations.py.
# parents[3] is therefore the project root (<repo>). If you move the file, edit this.
DEFAULT_PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PROJECT_ONLY = True
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787

WINDOWS_RESERVED_NAMES = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}

MODEL_KEY_HINTS = {
    "model",
    "modelid",
    "model_id",
    "selectedmodel",
    "selectedmodelid",
    "api_model",
}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class Conversation:
    """A Cline conversation/task with enough metadata for Markdown export."""

    id: str
    task: str = ""
    ts: int = 0
    cwd: str = ""
    history_model_id: str = ""
    first_model_id: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    total_cost: float = 0.0
    size: int = 0
    is_favorited: bool = False
    task_dir: Optional[Path] = None
    warnings: List[str] = field(default_factory=list)

    @property
    def activity_datetime(self) -> str:
        return format_ts(self.ts)

    @property
    def prompt_preview(self) -> str:
        return one_line(self.task, 180)

    @property
    def export_model(self) -> str:
        return self.first_model_id or self.history_model_id or "unknown-model"


@dataclass
class ExportResult:
    conversation: Conversation
    folder: Path
    files: List[Path]


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def load_json(path: Path, default: Any = None) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON in {path}: {exc}") from exc


def load_json_lenient(path: Path, default: Any = None) -> Any:
    """Load task-local JSON, tolerating partially-written/corrupt files."""
    try:
        return load_json(path, default=default)
    except RuntimeError as exc:
        print(f"warning: {exc}; using empty fallback", file=sys.stderr)
        return default


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def format_ts(ts: int) -> str:
    if not ts:
        return "unknown"
    try:
        return datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d %H:%M:%S")
    except (OverflowError, OSError, ValueError):
        return str(ts)


def filename_ts(ts: int) -> str:
    if not ts:
        return "unknown-time"
    try:
        return datetime.fromtimestamp(ts / 1000).strftime("%Y%m%d-%H%M%S")
    except (OverflowError, OSError, ValueError):
        return str(ts)


def one_line(text: Any, max_len: int = 120) -> str:
    raw = "" if text is None else str(text)
    compact = re.sub(r"\s+", " ", raw).strip()
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 1].rstrip() + "…"


def slugify(value: str, fallback: str = "untitled", max_len: int = 90) -> str:
    value = html.unescape(value or "")
    value = re.sub(r"[`*_#>\[\]()]", "", value)
    value = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", " ", value)
    value = re.sub(r"[^\w\s.+-]+", " ", value, flags=re.UNICODE)
    value = re.sub(r"[\s_]+", "-", value).strip("-.").lower()
    if not value:
        value = fallback
    if value.lower() in WINDOWS_RESERVED_NAMES:
        value = f"{value}-file"
    return value[:max_len].rstrip("-.") or fallback


def providerless_model_id(model_id: str) -> str:
    """Drop provider prefixes so openai/gpt-5.5 becomes gpt-5.5."""
    model_id = str(model_id or "unknown-model").strip().strip("/")
    if not model_id:
        return "unknown-model"
    parts = [part for part in re.split(r"[/\\]+", model_id) if part]
    return parts[-1] if parts else model_id


def providerless_model_slug(model_id: str) -> str:
    return slugify(providerless_model_id(model_id), fallback="unknown-model", max_len=70)


def pathish(value: Any) -> str:
    return str(value or "").replace("/", "\\").lower()


def is_relative_to_path(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except (OSError, ValueError):
        return False


def clean_title(title: str, fallback: str) -> str:
    title = re.sub(r"\s+", " ", title).strip(" -:#`*")
    return title[:140] if title else fallback


def derive_title(text: str, fallback: str = "Untitled") -> str:
    if not text:
        return fallback

    for line in text.splitlines():
        line = line.strip()
        match = re.match(r"^#{1,3}\s+(.+?)\s*$", line)
        if match:
            return clean_title(match.group(1), fallback)

    for line in text.splitlines():
        line = line.strip()
        match = re.match(r"^\*\*(.+?)\*\*:?$", line)
        if match and len(match.group(1)) <= 120:
            return clean_title(match.group(1), fallback)

    for line in text.splitlines():
        line = re.sub(r'^[\-*>"\s]+', "", line.strip())
        if len(line) >= 4:
            sentence = re.split(r"(?<=[.!?])\s+", line)[0]
            return clean_title(sentence, fallback)
    return fallback


def normalize_list_of_dicts(value: Any) -> List[Dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def strip_environment_details(text: str) -> str:
    return re.sub(r"<environment_details>.*?</environment_details>", "", text, flags=re.DOTALL).strip()


def extract_task_text_from_api_user(content: Any) -> str:
    chunks: List[str] = []
    if isinstance(content, str):
        chunks.append(content)
    elif isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                chunks.append(str(item.get("text", "")))
    text = "\n\n".join(chunks)
    match = re.search(r"<task>\s*(.*?)\s*</task>", text, flags=re.DOTALL)
    if match:
        return match.group(1).strip()
    return strip_environment_details(text)


def open_folder(path: Path) -> None:
    path = path.expanduser().resolve()
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ---------------------------------------------------------------------------
# Storage resolution and model detection
# ---------------------------------------------------------------------------

def resolve_storage_root(path: Path) -> Path:
    """Accept a Cline root, tasks folder, task folder, or file inside a task."""
    path = path.expanduser().resolve()
    if path.is_file():
        path = path.parent
    if (path / "state" / "taskHistory.json").exists() and (path / "tasks").exists():
        return path
    if path.name == "tasks" and path.parent.exists():
        return path.parent
    if (path / "ui_messages.json").exists() or (path / "api_conversation_history.json").exists():
        if path.parent.name == "tasks":
            return path.parent.parent
        return path
    return path


def find_model_strings(value: Any) -> Iterable[str]:
    """Yield likely model ids while walking arbitrary Cline JSON metadata."""
    if isinstance(value, dict):
        model_info = value.get("modelInfo")
        if isinstance(model_info, dict):
            model_id = model_info.get("modelId") or model_info.get("id") or model_info.get("model")
            if model_id:
                yield str(model_id)

        for key, child in value.items():
            key_norm = str(key).replace("-", "").replace("_", "").lower()
            if key_norm in MODEL_KEY_HINTS and isinstance(child, str) and looks_like_model_id(child):
                yield child
            elif key_norm.endswith("modelid") and isinstance(child, str) and looks_like_model_id(child):
                yield child
            else:
                yield from find_model_strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from find_model_strings(child)


def looks_like_model_id(value: str) -> bool:
    value = value.strip()
    if not value or len(value) > 160:
        return False
    lowered = value.lower()
    model_markers = (
        "claude", "gpt", "gemini", "openrouter", "sonnet", "opus", "haiku",
        "deepseek", "qwen", "llama", "mistral", "o1", "o3", "o4",
    )
    return any(marker in lowered for marker in model_markers)


def first_model_id(
    history_record: Dict[str, Any],
    ui_messages: Sequence[Dict[str, Any]],
    api_history: Sequence[Dict[str, Any]],
    metadata: Dict[str, Any],
) -> str:
    """Return the earliest model id associated with opening the conversation."""
    for event in ui_messages:
        for model in find_model_strings(event):
            return model

    history_model = history_record.get("modelId") or history_record.get("model")
    if history_model:
        return str(history_model)

    for source in (metadata, list(api_history)):
        for model in find_model_strings(source):
            return model

    return "unknown-model"


# ---------------------------------------------------------------------------
# Loading conversations
# ---------------------------------------------------------------------------

def load_task_files(task_dir: Optional[Path]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    if task_dir is None:
        return [], [], {}
    ui_messages = normalize_list_of_dicts(load_json_lenient(task_dir / "ui_messages.json", default=[]))
    api_history = normalize_list_of_dicts(load_json_lenient(task_dir / "api_conversation_history.json", default=[]))
    metadata_raw = load_json_lenient(task_dir / "task_metadata.json", default={})
    metadata = metadata_raw if isinstance(metadata_raw, dict) else {}
    return ui_messages, api_history, metadata


def conversation_from_history(record: Dict[str, Any], task_dir: Path) -> Conversation:
    ui_messages, api_history, metadata = load_task_files(task_dir)
    task = str(record.get("task", ""))
    if not task and api_history:
        for message in api_history:
            if message.get("role") == "user":
                task = extract_task_text_from_api_user(message.get("content"))
                if task:
                    break

    history_model = str(record.get("modelId", "") or "")
    return Conversation(
        id=str(record.get("id", task_dir.name)),
        task=task,
        ts=safe_int(record.get("ts", 0)) or newest_ts(ui_messages, api_history, task_dir),
        cwd=str(record.get("cwdOnTaskInitialization", "") or record.get("cwd", "")),
        history_model_id=history_model,
        first_model_id=first_model_id(record, ui_messages, api_history, metadata),
        tokens_in=safe_int(record.get("tokensIn", 0)),
        tokens_out=safe_int(record.get("tokensOut", 0)),
        total_cost=safe_float(record.get("totalCost", 0.0)),
        size=safe_int(record.get("size", 0)),
        is_favorited=bool(record.get("isFavorited", False)),
        task_dir=task_dir,
    )


def conversation_from_task_dir(task_dir: Path) -> Conversation:
    ui_messages, api_history, metadata = load_task_files(task_dir)
    task = ""
    cwd = ""
    ts = newest_ts(ui_messages, api_history, task_dir)

    for event in ui_messages:
        if event.get("type") == "say" and event.get("say") == "task" and event.get("text"):
            task = str(event.get("text", ""))
            break

    if not task and api_history:
        for message in api_history:
            if message.get("role") == "user":
                task = extract_task_text_from_api_user(message.get("content"))
                if task:
                    break

    if isinstance(metadata, dict):
        cwd = str(metadata.get("cwd") or metadata.get("workspace") or "")

    return Conversation(
        id=task_dir.name,
        task=task,
        ts=ts,
        cwd=cwd,
        first_model_id=first_model_id({}, ui_messages, api_history, metadata),
        task_dir=task_dir,
    )


def newest_ts(ui_messages: Sequence[Dict[str, Any]], api_history: Sequence[Dict[str, Any]], task_dir: Path) -> int:
    values: List[int] = []
    for item in list(ui_messages) + list(api_history):
        ts = safe_int(item.get("ts", 0))
        if ts:
            values.append(ts)
    if values:
        return max(values)
    return safe_int(task_dir.name)


def load_conversations(root: Path) -> List[Conversation]:
    root = resolve_storage_root(root)
    tasks_root = root / "tasks"
    history = load_json(root / "state" / "taskHistory.json", default=[])
    conversations: List[Conversation] = []

    if isinstance(history, list) and history:
        for record in history:
            if not isinstance(record, dict) or not record.get("id"):
                continue
            conversations.append(conversation_from_history(record, tasks_root / str(record["id"])))
    elif tasks_root.exists():
        for task_dir in sorted((p for p in tasks_root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True):
            conversations.append(conversation_from_task_dir(task_dir))
    elif (root / "ui_messages.json").exists() or (root / "api_conversation_history.json").exists():
        conversations.append(conversation_from_task_dir(root))

    conversations.sort(key=lambda c: c.ts or safe_int(c.id), reverse=True)
    return conversations


# ---------------------------------------------------------------------------
# Project filtering
# ---------------------------------------------------------------------------

def conversation_matches_project(conversation: Conversation, project_root: Path) -> bool:
    """Best-effort test for whether a Cline conversation belongs to a project."""
    project_root = project_root.expanduser().resolve()
    project_text = pathish(project_root)
    project_name = project_root.name.lower()
    checks = [conversation.cwd, conversation.task]

    if conversation.cwd:
        try:
            if is_relative_to_path(Path(conversation.cwd), project_root):
                return True
        except (OSError, ValueError):
            pass

    _ui_messages, _api_history, metadata = load_task_files(conversation.task_dir)
    if isinstance(metadata, dict):
        checks.extend(str(metadata.get(key, "")) for key in ("cwd", "workspace", "workspaceRoot", "projectRoot"))
        files = metadata.get("files_in_context") or metadata.get("files") or []
        if isinstance(files, list):
            for item in files:
                if isinstance(item, dict):
                    checks.append(str(item.get("path", "")))
                else:
                    checks.append(str(item))

    for value in checks:
        value_text = pathish(value)
        if not value_text:
            continue
        if project_text and project_text in value_text:
            return True
        if project_name and project_name in value_text:
            return True
    return False


def filter_conversations_for_project(conversations: Sequence[Conversation], project_root: Path, project_only: bool) -> List[Conversation]:
    if not project_only:
        return list(conversations)
    return [conversation for conversation in conversations if conversation_matches_project(conversation, project_root)]


# ---------------------------------------------------------------------------
# Conversation summary (for API / UI)
# ---------------------------------------------------------------------------

def conversation_to_summary(conversation: Conversation, project_root: Optional[Path] = None, exported: Optional[ExportResult] = None) -> Dict[str, Any]:
    project_match = conversation_matches_project(conversation, project_root) if project_root else False
    return {
        "id": conversation.id,
        "task": conversation.task,
        "preview": conversation.prompt_preview,
        "title": derive_title(conversation.task, f"Task {conversation.id}"),
        "ts": conversation.ts,
        "activity": conversation.activity_datetime,
        "cwd": conversation.cwd,
        "modelId": conversation.export_model,
        "modelName": providerless_model_id(conversation.export_model),
        "modelSlug": providerless_model_slug(conversation.export_model),
        "tokensIn": conversation.tokens_in,
        "tokensOut": conversation.tokens_out,
        "totalCost": conversation.total_cost,
        "taskDir": str(conversation.task_dir or ""),
        "projectMatch": project_match,
        "exportedFolder": str(exported.folder) if exported else "",
        "exportedFiles": [str(path) for path in exported.files] if exported else [],
    }


# ---------------------------------------------------------------------------
# UI event rendering
# ---------------------------------------------------------------------------

def role_for_ui_event(event: Dict[str, Any]) -> str:
    event_type = event.get("type", "event")
    say = event.get("say")
    ask = event.get("ask")
    if event_type == "say" and say == "task":
        return "User Task"
    if event_type == "say" and say in {"user_feedback", "user_feedback_diff"}:
        return "User Follow-up"
    if event_type == "ask" or ask:
        return f"Assistant Ask: {ask or 'ask'}"
    if say == "completion_result":
        return "Task Complete"
    if say == "reasoning":
        return "Assistant Reasoning"
    if say == "tool":
        return "Tool Activity"
    if say == "task_progress":
        return "Task Progress"
    if say:
        return f"Assistant: {say}"
    return str(event_type).title()


def render_ui_event_markdown(event: Dict[str, Any]) -> str:
    role = role_for_ui_event(event)
    ts = format_ts(safe_int(event.get("ts", 0)))
    text = event.get("text", "")
    if isinstance(text, (dict, list)):
        text = json.dumps(text, ensure_ascii=False, indent=2)
    text = str(text or "").strip()

    if event.get("say") == "api_req_started":
        text = one_line(text, 600)
    if not text and event.get("files"):
        text = "Files: " + ", ".join(map(str, event.get("files") or []))
    if not text:
        text = "_(no text)_"

    return f"### {role}\n\n- Time: `{ts}`\n\n{text}\n"


def api_content_to_markdown(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return json.dumps(content, ensure_ascii=False, indent=2)

    blocks: List[str] = []
    for item in content:
        if isinstance(item, dict):
            item_type = item.get("type")
            if item_type == "text":
                blocks.append(str(item.get("text", "")).strip())
            elif item_type == "tool_use":
                name = item.get("name", "tool")
                tool_input = item.get("input", {})
                blocks.append(f"#### Tool Use: `{name}`\n\n```json\n{json.dumps(tool_input, ensure_ascii=False, indent=2)}\n```")
            elif item_type == "tool_result":
                blocks.append(f"#### Tool Result\n\n```json\n{json.dumps(item, ensure_ascii=False, indent=2)}\n```")
            elif item_type == "thinking":
                blocks.append(f"#### Reasoning\n\n{str(item.get('thinking', '')).strip()}")
            elif item_type and str(item_type).endswith("encrypted"):
                continue
            else:
                blocks.append(f"```json\n{json.dumps(item, ensure_ascii=False, indent=2)}\n```")
        else:
            blocks.append(str(item))
    return "\n\n".join(block for block in blocks if block).strip()


def synthesize_ui_from_api(api_history: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    for message in api_history:
        role = message.get("role")
        if role == "user":
            events.append({
                "type": "say",
                "say": "task",
                "text": extract_task_text_from_api_user(message.get("content")),
                "ts": safe_int(message.get("ts", 0)),
            })
        elif role == "assistant":
            events.append({
                "type": "say",
                "say": "text",
                "text": api_content_to_markdown(message.get("content")),
                "ts": safe_int(message.get("ts", 0)),
            })
    return events


# ---------------------------------------------------------------------------
# Segment splitting (from cline_viewer.py)
# ---------------------------------------------------------------------------

def is_user_event(event: Dict[str, Any]) -> bool:
    event_type = event.get("type")
    say = event.get("say")
    ask = event.get("ask")
    return (
        (event_type == "say" and say in {"task", "user_feedback", "user_feedback_diff"})
        or event_type == "ask"
        or bool(ask)
    )


def is_completion_event(event: Dict[str, Any]) -> bool:
    say = str(event.get("say", "")).lower()
    ask = str(event.get("ask", "")).lower()
    text = str(event.get("text", "")).lower()
    return (
        say in {"completion_result", "attempt_completion"}
        or ask in {"completion_result", "attempt_completion"}
        or "attempt_completion" in text
        or "task complete" in text
        or "task completed" in text
    )


def split_ui_segments(ui_messages: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Split the flat event list into per-task segments separated at completion boundaries."""
    segments: List[List[Dict[str, Any]]] = []
    current: List[Dict[str, Any]] = []
    completed = False

    for event in ui_messages:
        if completed and is_user_event(event):
            if current:
                segments.append(current)
            current = []
            completed = False
        current.append(event)
        if is_completion_event(event):
            completed = True

    if current:
        segments.append(current)
    return segments


# ---------------------------------------------------------------------------
# Assistant response / title helpers (from cline_viewer.py)
# ---------------------------------------------------------------------------

def assistant_response_texts(api_history: Sequence[Dict[str, Any]]) -> List[str]:
    """Return user-visible assistant responses, excluding reasoning/tool noise."""
    responses: List[str] = []
    for message in api_history:
        if message.get("role") != "assistant":
            continue
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            responses.append(content.strip())
            continue
        if not isinstance(content, list):
            continue

        message_parts: List[str] = []
        for item in content:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type == "text" and str(item.get("text", "")).strip():
                message_parts.append(str(item.get("text", "")).strip())
            elif item_type == "tool_use":
                name = item.get("name")
                tool_input = item.get("input") or {}
                if name == "plan_mode_respond" and isinstance(tool_input, dict):
                    response = str(tool_input.get("response", "")).strip()
                    if response:
                        message_parts.append(response)
                elif name == "attempt_completion" and isinstance(tool_input, dict):
                    result = str(tool_input.get("result", "")).strip()
                    if result:
                        message_parts.append(result)
        if message_parts:
            responses.append("\n\n".join(message_parts))
    return responses


def first_assistant_title_from_api(api_history: Sequence[Dict[str, Any]], fallback: str) -> str:
    for text in assistant_response_texts(api_history):
        title = derive_title(text, fallback=fallback)
        if title and title != "Reasoning":
            return title
    return fallback


# ---------------------------------------------------------------------------
# Plan-mode extraction (from cline_viewer.py)
# ---------------------------------------------------------------------------

def extract_plan_responses(
    api_history: Sequence[Dict[str, Any]],
    ui_messages: Sequence[Dict[str, Any]],
) -> List[Tuple[str, str, int]]:
    """Return (title, response_text, ts) for each plan_mode_respond call."""
    plans: List[Tuple[str, str, int]] = []
    index = 1
    for message in api_history:
        if message.get("role") != "assistant":
            continue
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "tool_use" and item.get("name") == "plan_mode_respond":
                tool_input = item.get("input") or {}
                response = str(tool_input.get("response", "")).strip()
                if response:
                    title = derive_title(response, fallback=f"Plan Mode Response {index}")
                    plans.append((title, response, safe_int(message.get("ts", 0))))
                    index += 1

    # Fallback for UI-only plan-mode messages if API tool calls are unavailable.
    if not plans:
        for event in ui_messages:
            model_info = event.get("modelInfo") or {}
            if not isinstance(model_info, dict) or model_info.get("mode") != "plan":
                continue
            say = event.get("say")
            if say in {"text", "completion_result", "plan_mode_respond"} and event.get("text"):
                response = str(event.get("text", "")).strip()
                title = derive_title(response, fallback=f"Plan Mode Response {index}")
                plans.append((title, response, safe_int(event.get("ts", 0))))
                index += 1
    return plans


# ---------------------------------------------------------------------------
# Markdown renderers
# ---------------------------------------------------------------------------

def render_segment_markdown(
    conversation: Conversation,
    segment: List[Dict[str, Any]],
    segment_index: int,
    segment_count: int,
    api_history: Sequence[Dict[str, Any]],
    metadata: Dict[str, Any],
) -> str:
    title = first_assistant_title_from_api(
        api_history,
        fallback=derive_title(conversation.task, f"Task {conversation.id}"),
    )
    body = [
        f"# {title}",
        "",
        "## Metadata",
        "",
        f"- Task ID: `{conversation.id}`",
        f"- Segment: `{segment_index} / {segment_count}`",
        f"- Activity: `{conversation.activity_datetime}`",
        f"- Model: `{providerless_model_id(conversation.export_model)}`",
        f"- Full model ID: `{conversation.export_model}`",
        f"- Workspace: `{conversation.cwd or 'unknown'}`",
        f"- Tokens: `{conversation.tokens_in}` in / `{conversation.tokens_out}` out",
        f"- Cost: `${conversation.total_cost:.6f}`" if conversation.total_cost else "- Cost: `unknown`",
        "",
        "## Prompt Preview",
        "",
        conversation.task.strip() or "_(no prompt preview)_",
        "",
    ]

    files = metadata.get("files_in_context") if isinstance(metadata, dict) else None
    if isinstance(files, list) and files:
        body.extend(["## Files In Context", ""])
        for item in files:
            if isinstance(item, dict):
                body.append(f"- `{item.get('path', '')}` ({item.get('record_state', 'unknown')})")
            else:
                body.append(f"- `{item}`")
        body.append("")

    body.extend(["## Conversation Segment", ""])
    for event in segment:
        body.append(render_ui_event_markdown(event))
        body.append("")
    return "\n".join(body).rstrip() + "\n"


def render_plan_markdown(conversation: Conversation, title: str, response: str, index: int, ts: int) -> str:
    return "\n".join([
        f"# {title}",
        "",
        "## Metadata",
        "",
        f"- Task ID: `{conversation.id}`",
        f"- Plan Index: `{index}`",
        f"- Activity: `{format_ts(ts or conversation.ts)}`",
        f"- Model: `{providerless_model_id(conversation.export_model)}`",
        f"- Full model ID: `{conversation.export_model}`",
        f"- Workspace: `{conversation.cwd or 'unknown'}`",
        "",
        "## User Prompt Preview",
        "",
        conversation.task.strip() or "_(no prompt preview)_",
        "",
        "## Plan Mode Response",
        "",
        response.strip(),
        "",
    ])


def render_api_markdown(conversation: Conversation, api_history: Sequence[Dict[str, Any]]) -> str:
    title = derive_title(conversation.task, f"Task {conversation.id}")
    lines = [
        f"# API Conversation - {title}",
        "",
        f"- Task ID: `{conversation.id}`",
        f"- Model: `{providerless_model_id(conversation.export_model)}`",
        f"- Full model ID: `{conversation.export_model}`",
        "",
    ]
    for index, message in enumerate(api_history, start=1):
        role = str(message.get("role", "message")).title()
        ts = format_ts(safe_int(message.get("ts", 0)))
        lines.extend([
            f"## {index:03d}. {role}",
            "",
            f"- Time: `{ts}`",
            "",
            api_content_to_markdown(message.get("content")) or "_(empty)_",
            "",
        ])
    return "\n".join(lines).rstrip() + "\n"


def render_conversation_index(conversation: Conversation, files: Sequence[Path]) -> str:
    title = derive_title(conversation.task, f"Task {conversation.id}")
    lines = [
        f"# {title}",
        "",
        "## Metadata",
        "",
        f"- Task ID: `{conversation.id}`",
        f"- Model: `{providerless_model_id(conversation.export_model)}`",
        f"- Full model ID: `{conversation.export_model}`",
        f"- History model: `{conversation.history_model_id or 'unknown'}`",
        f"- Activity: `{conversation.activity_datetime}`",
        f"- Workspace: `{conversation.cwd or 'unknown'}`",
        f"- Tokens: `{conversation.tokens_in}` in / `{conversation.tokens_out}` out",
        f"- Cost: `${conversation.total_cost:.6f}`" if conversation.total_cost else "- Cost: `unknown`",
        f"- Favorited: `{conversation.is_favorited}`",
        "",
        "## Prompt Preview",
        "",
        conversation.task.strip() or "_(no prompt preview)_",
        "",
        "## Exported Files",
        "",
    ]
    root = files[0].parent if files else Path(".")
    for file in files:
        try:
            rel = file.relative_to(root).as_posix()
        except ValueError:
            rel = file.as_posix()
        lines.append(f"- [{file.name}]({rel})")
    lines.append("")
    return "\n".join(lines)


def render_top_index(results: Sequence[ExportResult], cline_root: Path, out_root: Path) -> str:
    by_model: Dict[str, List[ExportResult]] = {}
    for result in results:
        by_model.setdefault(providerless_model_id(result.conversation.export_model), []).append(result)

    lines = [
        "# Cline Conversations Export",
        "",
        f"- Cline root: `{cline_root}`",
        f"- Output folder: `{out_root}`",
        f"- Exported conversations: `{len(results)}`",
        f"- Generated: `{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
        "",
    ]

    for model in sorted(by_model, key=lambda m: m.lower()):
        group = sorted(by_model[model], key=lambda r: r.conversation.ts, reverse=True)
        lines.extend([f"## {model}", ""])
        for result in group:
            conv = result.conversation
            rel = (result.folder / "index.md").relative_to(out_root).as_posix()
            title = derive_title(conv.task, f"Task {conv.id}")
            lines.append(f"- [{title}]({rel}) — `{conv.activity_datetime}` — `{conv.id}`")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def conversation_folder_name(conversation: Conversation, used_names: set) -> str:
    model = providerless_model_slug(conversation.export_model)
    prompt = slugify(derive_title(conversation.task, "conversation"), fallback="conversation", max_len=80)
    base = f"{model}_{filename_ts(conversation.ts)}_{prompt}"
    name = base[:180].rstrip("-._")
    if name not in used_names:
        used_names.add(name)
        return name

    counter = 2
    while f"{name}-{counter}" in used_names:
        counter += 1
    final = f"{name}-{counter}"
    used_names.add(final)
    return final


def export_conversation(conversation: Conversation, out_root: Path, used_names: set, overwrite: bool = True) -> ExportResult:
    ui_messages, api_history, metadata = load_task_files(conversation.task_dir)

    if not ui_messages and api_history:
        ui_messages = synthesize_ui_from_api(api_history)

    folder = out_root / conversation_folder_name(conversation, used_names)
    written: List[Path] = []

    # --- Numbered segment files ---
    segments = split_ui_segments(ui_messages) or [[]]
    base_title = first_assistant_title_from_api(
        api_history,
        fallback=derive_title(conversation.task, f"Task {conversation.id}"),
    )
    for i, segment in enumerate(segments, start=1):
        seg_title = base_title if i == 1 else f"{base_title} Part {i}"
        filename = f"{i:02d}-{slugify(seg_title, fallback=f'task-{conversation.id}-segment-{i}')}.md"
        seg_path = folder / filename
        if overwrite or not seg_path.exists():
            write_text(seg_path, render_segment_markdown(conversation, segment, i, len(segments), api_history, metadata))
        written.append(seg_path)

    # --- Plan-mode response files ---
    plans = extract_plan_responses(api_history, ui_messages)
    for i, (title, response, ts) in enumerate(plans, start=1):
        plan_filename = f"{i:02d}-{slugify(title, fallback=f'plan-{i}')}.md"
        plan_path = folder / "plans" / plan_filename
        if overwrite or not plan_path.exists():
            write_text(plan_path, render_plan_markdown(conversation, title, response, i, ts))
        written.append(plan_path)

    # --- API conversation ---
    if api_history:
        api_path = folder / "api_conversation.md"
        if overwrite or not api_path.exists():
            write_text(api_path, render_api_markdown(conversation, api_history))
        written.append(api_path)

    # --- metadata.json ---
    metadata_path = folder / "metadata.json"
    if overwrite or not metadata_path.exists():
        payload = {
            "id": conversation.id,
            "task": conversation.task,
            "firstModelId": conversation.export_model,
            "modelName": providerless_model_id(conversation.export_model),
            "historyModelId": conversation.history_model_id,
            "activity": conversation.activity_datetime,
            "ts": conversation.ts,
            "cwd": conversation.cwd,
            "tokensIn": conversation.tokens_in,
            "tokensOut": conversation.tokens_out,
            "totalCost": conversation.total_cost,
            "taskDir": str(conversation.task_dir or ""),
            "segments": len(segments),
            "plans": len(plans),
        }
        write_text(metadata_path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    written.append(metadata_path)

    # --- index.md ---
    index_path = folder / "index.md"
    all_files = [index_path] + written
    if overwrite or not index_path.exists():
        write_text(index_path, render_conversation_index(conversation, all_files))
    return ExportResult(conversation=conversation, folder=folder, files=all_files)


def export_all(
    root: Path,
    out_root: Path,
    limit: Optional[int] = None,
    overwrite: bool = True,
    project_root: Path = DEFAULT_PROJECT_ROOT,
    project_only: bool = DEFAULT_PROJECT_ONLY,
    delete_after_export: bool = False,
    confirm_delete: bool = False,
) -> List[ExportResult]:
    root = resolve_storage_root(root)
    out_root = out_root.expanduser().resolve()
    conversations = filter_conversations_for_project(load_conversations(root), project_root, project_only)
    if limit is not None:
        conversations = conversations[:limit]

    used_names: set = set()
    results: List[ExportResult] = []
    for conversation in conversations:
        result = export_conversation(conversation, out_root, used_names, overwrite=overwrite)
        results.append(result)
        if delete_after_export:
            delete_conversation_after_export(root, conversation, result, confirm_delete=confirm_delete)

    write_text(out_root / "_index.md", render_top_index(results, root, out_root))
    return results


# ---------------------------------------------------------------------------
# Delete-after-export (move to backup — intentionally non-destructive)
# ---------------------------------------------------------------------------

def exported_files_exist(result: ExportResult) -> bool:
    return bool(result.files) and all(path.exists() and path.is_file() for path in result.files)


def delete_conversation_after_export(root: Path, conversation: Conversation, result: ExportResult, confirm_delete: bool = False) -> Path:
    """Remove an exported conversation from active Cline storage, with backups."""
    if not confirm_delete:
        raise RuntimeError("Refusing to delete from Cline storage without --confirm-delete")
    if not exported_files_exist(result):
        raise RuntimeError(f"Refusing to delete {conversation.id}: exported files are missing")
    if conversation.task_dir is None or not conversation.task_dir.exists():
        raise RuntimeError(f"Refusing to delete {conversation.id}: task folder does not exist")

    root = resolve_storage_root(root)
    backup_root = root / "exported_conversation_backups" / f"{filename_ts(conversation.ts)}_{conversation.id}"
    backup_root.mkdir(parents=True, exist_ok=True)

    history_path = root / "state" / "taskHistory.json"
    history = load_json(history_path, default=[])
    if isinstance(history, list):
        write_text(backup_root / "taskHistory.before.json", json.dumps(history, ensure_ascii=False, indent=2) + "\n")
        removed_records = [record for record in history if isinstance(record, dict) and str(record.get("id", "")) == conversation.id]
        write_text(backup_root / "taskHistory.removed-records.json", json.dumps(removed_records, ensure_ascii=False, indent=2) + "\n")
        kept = [record for record in history if not (isinstance(record, dict) and str(record.get("id", "")) == conversation.id)]
        write_text(history_path, json.dumps(kept, ensure_ascii=False, indent=2) + "\n")

    task_backup = backup_root / "task"
    if task_backup.exists():
        task_backup = backup_root / f"task-{datetime.now().strftime('%H%M%S')}"
    shutil.move(str(conversation.task_dir), str(task_backup))
    write_text(
        backup_root / "README.md",
        f"# Backed up Cline conversation {conversation.id}\n\nExport folder: `{result.folder}`\n\nOriginal task dir: `{conversation.task_dir}`\n",
    )
    return backup_root


# ---------------------------------------------------------------------------
# Preview helper (used by the server)
# ---------------------------------------------------------------------------

def markdown_for_preview(conversation: Conversation) -> Dict[str, Any]:
    """Return segments + plans + flat markdown for the viewer UI."""
    ui_messages, api_history, metadata = load_task_files(conversation.task_dir)
    if not ui_messages and api_history:
        ui_messages = synthesize_ui_from_api(api_history)

    segments = split_ui_segments(ui_messages) or [[]]
    plans = extract_plan_responses(api_history, ui_messages)

    segment_markdowns = [
        render_segment_markdown(conversation, segment, i, len(segments), api_history, metadata)
        for i, segment in enumerate(segments, start=1)
    ]
    plan_items = [
        {"title": title, "markdown": render_plan_markdown(conversation, title, response, i, ts)}
        for i, (title, response, ts) in enumerate(plans, start=1)
    ]
    # Flat markdown for simple view (first segment only, for backwards compat)
    flat_markdown = segment_markdowns[0] if segment_markdowns else ""

    return {
        "segments": segment_markdowns,
        "plans": plan_items,
        "markdown": flat_markdown,
    }


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------

class ViewerServer:
    def __init__(self, root: Path, out_root: Path, project_root: Path, project_only: bool = True):
        self.root = resolve_storage_root(root)
        self.out_root = out_root.expanduser().resolve()
        self.project_root = project_root.expanduser().resolve()
        self.project_only = project_only
        self.all_conversations = load_conversations(self.root)
        self.conversations = filter_conversations_for_project(self.all_conversations, self.project_root, self.project_only)
        self.by_id = {conversation.id: conversation for conversation in self.conversations}
        self.export_cache: Dict[str, ExportResult] = {}
        self.used_names: set = set()

    def refresh(self) -> None:
        self.all_conversations = load_conversations(self.root)
        self.conversations = filter_conversations_for_project(self.all_conversations, self.project_root, self.project_only)
        self.by_id = {conversation.id: conversation for conversation in self.conversations}

    def export_for(self, conversation: Conversation) -> ExportResult:
        if conversation.id not in self.export_cache:
            self.export_cache[conversation.id] = export_conversation(conversation, self.out_root, self.used_names)
        return self.export_cache[conversation.id]

    def handler_class(self):
        server_state = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                sys.stderr.write("[cline-conversations] " + fmt % args + "\n")

            def do_GET(self) -> None:  # noqa: N802 - stdlib API
                parsed = urllib.parse.urlparse(self.path)
                qs = urllib.parse.parse_qs(parsed.query)
                try:
                    if parsed.path == "/":
                        self.send_html(INDEX_HTML)
                    elif parsed.path == "/api/conversations":
                        data = {
                            "root": str(server_state.root),
                            "out": str(server_state.out_root),
                            "projectRoot": str(server_state.project_root),
                            "projectOnly": server_state.project_only,
                            "total": len(server_state.all_conversations),
                            "visible": len(server_state.conversations),
                            "conversations": [
                                conversation_to_summary(c, server_state.project_root, server_state.export_cache.get(c.id))
                                for c in server_state.conversations
                            ],
                        }
                        self.send_json(data)
                    elif parsed.path == "/api/conversation":
                        conversation = self.get_conversation(qs)
                        if not conversation:
                            return
                        exported = server_state.export_cache.get(conversation.id)
                        preview = markdown_for_preview(conversation)
                        self.send_json({
                            "summary": conversation_to_summary(conversation, server_state.project_root, exported),
                            "segments": preview["segments"],
                            "plans": preview["plans"],
                            "markdown": preview["markdown"],
                        })
                    elif parsed.path == "/api/export":
                        conversation = self.get_conversation(qs)
                        if not conversation:
                            return
                        exported = server_state.export_for(conversation)
                        self.send_json({"ok": True, "summary": conversation_to_summary(conversation, server_state.project_root, exported)})
                    elif parsed.path == "/api/export-all":
                        for conversation in server_state.conversations:
                            server_state.export_for(conversation)
                        write_text(
                            server_state.out_root / "_index.md",
                            render_top_index(list(server_state.export_cache.values()), server_state.root, server_state.out_root),
                        )
                        self.send_json({"ok": True, "count": len(server_state.conversations), "out": str(server_state.out_root)})
                    elif parsed.path == "/api/export-delete":
                        conversation = self.get_conversation(qs)
                        if not conversation:
                            return
                        confirm = (qs.get("confirm") or [""])[0]
                        if confirm != "DELETE":
                            self.send_error(400, "Type DELETE to confirm removal from active Cline storage")
                            return
                        exported = server_state.export_for(conversation)
                        backup = delete_conversation_after_export(server_state.root, conversation, exported, confirm_delete=True)
                        server_state.export_cache.pop(conversation.id, None)
                        server_state.refresh()
                        self.send_json({"ok": True, "backup": str(backup), "id": conversation.id})
                    elif parsed.path == "/api/open-folder":
                        raw = (qs.get("path") or [str(server_state.out_root)])[0]
                        folder = Path(raw)
                        if not folder.exists() or not folder.is_dir():
                            folder = server_state.out_root
                        open_folder(folder)
                        self.send_json({"ok": True, "folder": str(folder)})
                    elif parsed.path == "/file":
                        raw = (qs.get("path") or [""])[0]
                        self.send_file(Path(raw))
                    else:
                        self.send_error(404, "Not found")
                except Exception as exc:  # pragma: no cover
                    self.send_error(500, str(exc))

            def get_conversation(self, qs: Dict[str, List[str]]) -> Optional[Conversation]:
                conv_id = (qs.get("id") or [""])[0]
                conversation = server_state.by_id.get(conv_id)
                if not conversation:
                    self.send_error(404, "Conversation not found")
                    return None
                return conversation

            def send_json(self, data: Any) -> None:
                payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def send_html(self, text: str) -> None:
                payload = text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def send_file(self, path: Path) -> None:
                path = path.expanduser().resolve()
                out_root = server_state.out_root.resolve()
                if out_root not in path.parents and path != out_root:
                    self.send_error(403, "Only exported files may be served")
                    return
                if not path.exists() or not path.is_file():
                    self.send_error(404, "File not found")
                    return
                payload = path.read_bytes()
                content_type = mimetypes.guess_type(str(path))[0] or "text/plain"
                self.send_response(200)
                self.send_header("Content-Type", content_type + "; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        return Handler


# ---------------------------------------------------------------------------
# Browser UI HTML
# ---------------------------------------------------------------------------

INDEX_HTML = r"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Cline Conversations Puller</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0d1117; --panel: #111827; --panel2: #161b22; --line: #30363d;
      --text: #e6edf3; --muted: #8b949e; --accent: #58a6ff;
      --good: #3fb950; --danger: #f85149; --warn: #d29922;
    }
    * { box-sizing: border-box; }
    body { margin: 0; background: var(--bg); color: var(--text); font: 14px/1.45 system-ui, -apple-system, Segoe UI, sans-serif; }
    .app { display: grid; grid-template-columns: 390px 1fr; height: 100vh; overflow: hidden; }
    aside { border-right: 1px solid var(--line); background: linear-gradient(180deg,#0f172a,#0d1117); overflow: hidden; display: flex; flex-direction: column; }
    header { padding: 16px; border-bottom: 1px solid var(--line); }
    h1 { margin: 0 0 8px; font-size: 18px; }
    input { width: 100%; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--line); background: #0b1220; color: var(--text); outline: none; }
    .list { overflow: auto; padding: 8px; }
    .card { border: 1px solid transparent; background: rgba(22,27,34,.78); padding: 12px; margin: 8px 0; border-radius: 12px; cursor: pointer; }
    .card:hover, .card.active { border-color: var(--accent); background: #162033; }
    .preview { font-weight: 650; margin-bottom: 8px; }
    .meta { color: var(--muted); font-size: 12px; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    .pill { display: inline-block; padding: 2px 7px; border: 1px solid var(--line); border-radius: 999px; color: var(--muted); font-size: 12px; }
    .pill.good { color: var(--good); border-color: var(--good); }
    main { overflow: auto; }
    .toolbar { position: sticky; top: 0; z-index: 2; padding: 14px 18px; border-bottom: 1px solid var(--line); background: rgba(13,17,23,.95); backdrop-filter: blur(8px); display: flex; justify-content: space-between; gap: 12px; align-items: center; }
    .actions { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
    button { color: var(--text); background: #1f6feb; border: 0; border-radius: 10px; padding: 9px 12px; cursor: pointer; }
    button.secondary { background: #21262d; border: 1px solid var(--line); }
    button.danger { background: var(--danger); }
    button:disabled { opacity: .55; cursor: not-allowed; }
    .content { max-width: 1480px; margin: 0 auto; padding: 22px; }
    .empty { color: var(--muted); padding: 48px; text-align: center; }
    /* Reader layout */
    .reader { display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 18px; align-items: start; }
    .sidebar { display: flex; flex-direction: column; gap: 12px; position: sticky; top: 78px; max-height: calc(100vh - 112px); overflow: auto; }
    .panel { border: 1px solid var(--line); border-radius: 14px; background: #101722; padding: 14px; }
    .panel h2 { font-size: 13px; color: var(--muted); text-transform: uppercase; letter-spacing: .08em; margin: 4px 4px 10px; }
    details { border-top: 1px solid var(--line); padding: 8px 0; }
    details:first-of-type { border-top: 0; }
    summary { cursor: pointer; font-weight: 700; color: var(--text); list-style: none; padding: 2px 4px; }
    summary::-webkit-details-marker { display: none; }
    summary::before { content: '▸'; display: inline-block; width: 18px; color: var(--muted); }
    details[open] summary::before { content: '▾'; }
    .chapter { display: block; width: 100%; text-align: left; margin: 7px 0 0; background: #161b22; border: 1px solid var(--line); color: var(--text); border-radius: 10px; padding: 8px 10px; font-size: 13px; }
    .chapter:hover, .chapter.active { border-color: var(--accent); background: #162033; }
    .doc { min-width: 0; }
    .doc-actions { display: flex; gap: 10px; align-items: center; justify-content: space-between; margin: 0 0 12px; }
    .doc-title { font-weight: 800; font-size: 16px; }
    pre { white-space: pre-wrap; word-break: break-word; background: #0b1220; border: 1px solid var(--line); border-radius: 12px; padding: 18px; overflow: auto; max-height: calc(100vh - 220px); }
    @media (max-width: 1100px) { .reader { grid-template-columns: 1fr; } .sidebar { position: relative; top: auto; max-height: none; } }
    @media (max-width: 880px) { .app { grid-template-columns: 1fr; } aside { height: 36vh; } main { height: 64vh; } }
  </style>
</head>
<body>
<div class="app">
  <aside>
    <header>
      <h1>Cline Conversations Puller</h1>
      <input id="search" placeholder="Search prompts, models, paths..." />
      <p class="meta" id="stats">Loading...</p>
    </header>
    <div id="list" class="list"></div>
  </aside>
  <main>
    <div class="toolbar">
      <div>
        <strong id="title">Select a conversation</strong>
        <div class="meta" id="subtitle"></div>
      </div>
      <div class="actions">
        <button class="secondary" onclick="openOut()">Open output folder</button>
        <button onclick="exportAll()">Export all visible</button>
      </div>
    </div>
    <div id="content" class="content"><div class="empty">Pick a conversation from the left.</div></div>
  </main>
</div>
<script>
let payload = null, conversations = [], activeId = null, active = null;
let activeChapter = { kind: 'segment', index: 0 };

const esc = s => (s ?? '').toString().replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function loadList() {
  payload = await fetch('/api/conversations').then(r => r.json());
  conversations = payload.conversations;
  renderList();
  document.getElementById('stats').innerHTML =
    `<span>${payload.visible}/${payload.total} conversations</span>` +
    `<span class="pill good">project: ${esc(payload.projectRoot)}</span>` +
    `<span>out: ${esc(payload.out)}</span>`;
}

function renderList() {
  const q = document.getElementById('search').value.toLowerCase();
  const rows = conversations.filter(c =>
    [c.title, c.preview, c.cwd, c.modelName, c.activity].join(' ').toLowerCase().includes(q)
  );
  document.getElementById('list').innerHTML = rows.map(c => `
    <div class="card ${c.id === activeId ? 'active' : ''}" onclick="openConversation('${esc(c.id)}')">
      <div class="meta">
        <span class="pill">${esc(c.modelName)}</span>
        <span>${esc(c.activity)}</span>
        ${c.exportedFolder ? '<span class="pill good">exported</span>' : ''}
      </div>
      <div class="preview">${esc(c.preview || '(no prompt)')}</div>
      <div class="meta"><span>${esc(c.cwd || 'unknown workspace')}</span></div>
    </div>`).join('') || '<div class="empty">No conversations match.</div>';
}

async function openConversation(id) {
  activeId = id;
  renderList();
  document.getElementById('content').innerHTML = '<div class="empty">Loading conversation…</div>';
  active = await fetch('/api/conversation?id=' + encodeURIComponent(id)).then(r => r.json());
  const s = active.summary;
  document.getElementById('title').textContent = s.title || s.id;
  document.getElementById('subtitle').innerHTML =
    `<span>${esc(s.modelName)}</span><span>${esc(s.activity)}</span><span>${esc(s.cwd || '')}</span>`;
  activeChapter = { kind: 'segment', index: 0 };
  renderChapter();
}

function renderChapter() {
  if (!active) return;
  const segs = active.segments || [];
  const plans = active.plans || [];
  const kind = activeChapter.kind;
  const idx = activeChapter.index;

  const md = kind === 'plan'
    ? (plans[idx] ? plans[idx].markdown : '')
    : (segs[idx] || '');
  const selectedTitle = kind === 'plan'
    ? (plans[idx] ? plans[idx].title : `Plan ${idx + 1}`)
    : `Task Segment ${idx + 1}`;

  const s = active.summary;
  document.getElementById('content').innerHTML = `
    <div class="reader">
      <div class="sidebar">
        <div class="panel">
          <div class="meta" style="flex-direction:column;align-items:flex-start;gap:4px">
            <strong>${esc(s.modelName)}</strong>
            <span>Task ${esc(s.id)}</span>
            <span>${esc(s.activity)}</span>
            <span>${esc(s.cwd || 'unknown workspace')}</span>
            <span>${esc(s.exportedFolder ? 'Exported ✓' : 'Not yet exported')}</span>
          </div>
        </div>
        <div class="panel">
          <h2>Chapters</h2>
          <details open>
            <summary>Task Segments (${segs.length})</summary>
            ${segs.map((_, i) => `<button class="chapter ${kind === 'segment' && idx === i ? 'active' : ''}" onclick="selectChapter('segment',${i})">Segment ${i + 1}</button>`).join('')}
          </details>
          <details ${plans.length ? 'open' : ''}>
            <summary>Plan Mode Responses (${plans.length})</summary>
            ${plans.length
              ? plans.map((p, i) => `<button class="chapter ${kind === 'plan' && idx === i ? 'active' : ''}" onclick="selectChapter('plan',${i})">Plan ${i + 1}<br><span class="meta">${esc(p.title)}</span></button>`).join('')
              : '<p class="meta" style="padding:4px 6px">No plan responses found.</p>'}
          </details>
        </div>
        <div style="display:flex;flex-direction:column;gap:8px;padding:4px 0">
          <button onclick="exportSelected()">Export selected</button>
          <button class="secondary" onclick="openExportFolder()" ${s.exportedFolder ? '' : 'disabled'}>Open export folder</button>
          <button class="danger" onclick="exportDelete()">Export then remove from Cline</button>
        </div>
      </div>
      <section class="doc">
        <div class="doc-actions">
          <div class="doc-title">${esc(selectedTitle)}</div>
        </div>
        <pre>${esc(md)}</pre>
      </section>
    </div>`;
}

function selectChapter(kind, index) {
  activeChapter = { kind, index };
  renderChapter();
}

async function exportSelected() {
  if (!activeId) return;
  const res = await fetch('/api/export?id=' + encodeURIComponent(activeId)).then(r => r.json());
  active.summary = res.summary;
  const i = conversations.findIndex(c => c.id === activeId);
  if (i >= 0) conversations[i] = res.summary;
  renderList();
  renderChapter();
  alert('Exported to ' + res.summary.exportedFolder);
}

async function exportAll() {
  const res = await fetch('/api/export-all').then(r => r.json());
  alert(`Exported ${res.count} visible conversations to ${res.out}`);
  await loadList();
}

async function exportDelete() {
  if (!activeId) return;
  const typed = prompt('This will export, back up, then remove this conversation from active Cline storage.\nType DELETE to continue.');
  if (typed !== 'DELETE') return;
  const res = await fetch(
    '/api/export-delete?id=' + encodeURIComponent(activeId) + '&confirm=DELETE'
  ).then(async r => { if (!r.ok) throw new Error(await r.text()); return r.json(); });
  alert('Removed from active Cline storage.\nBackup: ' + res.backup);
  activeId = null;
  active = null;
  await loadList();
  document.getElementById('content').innerHTML = '<div class="empty">Conversation exported and removed from active Cline storage.</div>';
}

async function openExportFolder() {
  if (active?.summary?.exportedFolder)
    await fetch('/api/open-folder?path=' + encodeURIComponent(active.summary.exportedFolder));
}

async function openOut() {
  await fetch('/api/open-folder?path=' + encodeURIComponent(payload.out));
}

document.getElementById('search').addEventListener('input', renderList);
loadList();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------

def cmd_serve(args: argparse.Namespace) -> int:
    root = resolve_storage_root(Path(args.root))
    viewer = ViewerServer(root, Path(args.out), Path(args.project_root), project_only=not args.all_projects)
    address = (args.host, args.port)
    httpd = ThreadingHTTPServer(address, viewer.handler_class())
    url = f"http://{args.host}:{args.port}"
    print(f"Serving Cline Conversations Puller at {url}")
    print(f"Cline root: {viewer.root}")
    print(f"Output: {viewer.out_root}")
    print(f"Project root: {viewer.project_root} ({'filtered' if viewer.project_only else 'all projects'})")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
    finally:
        httpd.server_close()
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    root = resolve_storage_root(Path(args.root))
    all_conversations = load_conversations(root)
    project_root = Path(args.project_root)
    project_only = not args.all_projects
    conversations = filter_conversations_for_project(all_conversations, project_root, project_only)
    print(f"Cline root: {root}")
    print(f"Project root: {project_root.expanduser().resolve()}")
    print(f"Found {len(all_conversations)} conversations; showing {len(conversations)}")
    for conversation in conversations[: args.limit]:
        print(
            f"{conversation.activity_datetime}  "
            f"{providerless_model_id(conversation.export_model)}  "
            f"{conversation.id}  "
            f"{conversation.prompt_preview}"
        )
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    root = Path(args.root)
    out_root = Path(args.out)
    results = export_all(
        root,
        out_root,
        limit=args.limit,
        overwrite=not args.no_overwrite,
        project_root=Path(args.project_root),
        project_only=not args.all_projects,
        delete_after_export=args.delete_after_export,
        confirm_delete=args.confirm_delete,
    )
    file_count = sum(len(result.files) for result in results)
    print(f"Exported {len(results)} conversations / {file_count} files")
    print(f"Output: {out_root.expanduser().resolve()}")
    print(f"Index:  {out_root.expanduser().resolve() / '_index.md'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export Cline conversations to Markdown with model-first names, segment splitting, and plan-mode extraction.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent(
            f"""
            Examples:
              python export_cline_conversations.py
              python export_cline_conversations.py --limit 25
              python export_cline_conversations.py scan --limit 10
              python export_cline_conversations.py export --root "{DEFAULT_CLINE_ROOT}" --out "{DEFAULT_OUTPUT_DIR}"
              python export_cline_conversations.py serve

            Defaults:
              Cline root: {DEFAULT_CLINE_ROOT}
              Output:     {DEFAULT_OUTPUT_DIR}
              Project:    {DEFAULT_PROJECT_ROOT}
            """
        ),
    )
    sub = parser.add_subparsers(dest="command")

    scan = sub.add_parser("scan", help="List discovered Cline conversations without exporting")
    scan.add_argument("--root", default=str(DEFAULT_CLINE_ROOT))
    scan.add_argument("--project-root", default=str(DEFAULT_PROJECT_ROOT))
    scan.add_argument("--all-projects", action="store_true")
    scan.add_argument("--limit", type=int, default=25)
    scan.set_defaults(func=cmd_scan)

    export = sub.add_parser("export", help="Export conversations to Markdown")
    export.add_argument("--root", default=str(DEFAULT_CLINE_ROOT))
    export.add_argument("--out", default=str(DEFAULT_OUTPUT_DIR))
    export.add_argument("--project-root", default=str(DEFAULT_PROJECT_ROOT))
    export.add_argument("--all-projects", action="store_true")
    export.add_argument("--limit", type=int, default=None)
    export.add_argument("--no-overwrite", action="store_true")
    export.add_argument("--delete-after-export", action="store_true")
    export.add_argument("--confirm-delete", action="store_true")
    export.set_defaults(func=cmd_export)

    serve = sub.add_parser("serve", help="Open the local dark HTML chapter-navigation viewer")
    serve.add_argument("--root", default=str(DEFAULT_CLINE_ROOT))
    serve.add_argument("--out", default=str(DEFAULT_OUTPUT_DIR))
    serve.add_argument("--project-root", default=str(DEFAULT_PROJECT_ROOT))
    serve.add_argument("--all-projects", action="store_true")
    serve.add_argument("--host", default=DEFAULT_HOST)
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.add_argument("--no-browser", action="store_true")
    serve.set_defaults(func=cmd_serve)

    # Also support args directly on the main command for no-subcommand convenience.
    parser.add_argument("--root", default=str(DEFAULT_CLINE_ROOT), help=argparse.SUPPRESS)
    parser.add_argument("--out", default=str(DEFAULT_OUTPUT_DIR), help=argparse.SUPPRESS)
    parser.add_argument("--project-root", default=str(DEFAULT_PROJECT_ROOT), help=argparse.SUPPRESS)
    parser.add_argument("--all-projects", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--limit", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--no-overwrite", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--delete-after-export", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--confirm-delete", action="store_true", help=argparse.SUPPRESS)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        args.func = cmd_export
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
