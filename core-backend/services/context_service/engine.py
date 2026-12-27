"""Short-lived session Context Engine with numbered results, sticky axes, media context, and TTL expiry."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional


class ContextEngine:
    """Tracks active device, app, sticky control axis (scroll/volume/brightness/seek), numbered results, and contacts."""

    def __init__(self, ttl_seconds: int = 900) -> None:
        self.ttl_seconds = ttl_seconds
        self.active_device_id: Optional[str] = "macos-local"
        self.active_app: Optional[str] = None
        self.selected_item: Optional[str] = None
        self.recent_results: List[str] = []
        self.numbered_results: List[Dict[str, Any]] = []
        self.pending_contacts: List[Dict[str, Any]] = []
        self.active_axis: Optional[str] = None        # "scroll" | "volume" | "brightness" | "swipe" | "seek"
        self.active_direction: Optional[str] = None   # "up" | "down" | "left" | "right"
        self.active_amount: int = 1
        self.media_context: Dict[str, Any] = {}
        self.reader_chunks: List[str] = []
        self.reader_index: int = 0
        self.reader_active: bool = False
        self.reader_source: str = ""
        self.pagination_pending: bool = False
        self.pagination_browser: str = ""
        self.pagination_stage: str = "idle"  # "idle" | "ask_next" | "ask_which"
        self.last_query: Optional[str] = None
        self.last_task_id: Optional[str] = None
        self.updated_at: float = time.time()

    def _is_expired(self) -> bool:
        return (time.time() - self.updated_at) > self.ttl_seconds

    def clear(self) -> None:
        self.active_app = None
        self.selected_item = None
        self.recent_results = []
        self.numbered_results = []
        self.pending_contacts = []
        self.active_axis = None
        self.active_direction = None
        self.active_amount = 1
        self.media_context = {}
        self.last_query = None
        self.last_task_id = None
        self.pagination_pending = False
        self.pagination_browser = ""
        self.pagination_stage = "idle"
        self.updated_at = time.time()

    def set_pagination(self, pending: bool, stage: str = "idle", browser: str = "") -> None:
        self.pagination_pending = bool(pending)
        self.pagination_stage = stage if pending else "idle"
        if browser:
            self.pagination_browser = browser
        self.updated_at = time.time()

    def set_sticky_control(self, axis: str, direction: Optional[str] = None, amount: int = 1) -> None:
        self.active_axis = axis
        if direction:
            self.active_direction = direction
        self.active_amount = max(1, amount)
        self.updated_at = time.time()

    def set_reader(self, chunks: List[str], source: str = "Screen") -> None:
        self.reader_chunks = list(chunks)
        self.reader_index = 0
        self.reader_active = bool(chunks)
        self.reader_source = source
        self.updated_at = time.time()

    def set_reader_progress(self, index: int, active: bool) -> None:
        if self.reader_chunks:
            self.reader_index = max(0, min(len(self.reader_chunks) - 1, int(index)))
        self.reader_active = bool(active)
        self.updated_at = time.time()

    def update(
        self,
        device_id: Optional[str] = None,
        app_name: Optional[str] = None,
        selected_item: Optional[str] = None,
        results: Optional[List[str]] = None,
        numbered_results: Optional[List[Dict[str, Any]]] = None,
        pending_contacts: Optional[List[Dict[str, Any]]] = None,
        media_context: Optional[Dict[str, Any]] = None,
        query: Optional[str] = None,
        task_id: Optional[str] = None,
    ) -> None:
        if device_id is not None:
            self.active_device_id = device_id
        if app_name is not None:
            self.active_app = app_name
        if selected_item is not None:
            self.selected_item = selected_item
        if results is not None:
            self.recent_results = list(results[:20])
            if results and selected_item is None:
                self.selected_item = results[0]
        if numbered_results is not None:
            self.numbered_results = list(numbered_results[:15])
        if pending_contacts is not None:
            self.pending_contacts = list(pending_contacts[:15])
        if media_context is not None:
            self.media_context = dict(media_context)
        if query is not None:
            self.last_query = query
        if task_id is not None:
            self.last_task_id = task_id
        self.updated_at = time.time()

    def get_last_query(self) -> Optional[str]:
        if self._is_expired():
            self.clear()
            return None
        return self.last_query

    def resolve_reference(self, phrase: str) -> Optional[str]:
        if self._is_expired():
            self.clear()
            return None
        low = phrase.lower()
        if "first" in low and self.recent_results:
            return self.recent_results[0]
        if any(w in low for w in ("it", "that")) and self.selected_item:
            return self.selected_item
        return None

    def snapshot(self) -> Dict[str, Any]:
        if self._is_expired():
            self.clear()
        return {
            "active_device_id": self.active_device_id,
            "active_app": self.active_app,
            "selected_item": self.selected_item,
            "recent_results": self.recent_results,
            "numbered_results": self.numbered_results,
            "pending_contacts": self.pending_contacts,
            "active_axis": self.active_axis,
            "active_direction": self.active_direction,
            "media_context": self.media_context,
            "last_query": self.last_query,
            "last_task_id": self.last_task_id,
            "pagination_pending": self.pagination_pending,
            "pagination_stage": self.pagination_stage,
            "pagination_browser": self.pagination_browser,
            "expires_in_seconds": max(0, int(self.ttl_seconds - (time.time() - self.updated_at))),
        }
