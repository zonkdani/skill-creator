#!/usr/bin/env python3
"""Persistent performance metrics and workflow history (JSON store, stdlib only)."""

import json
import os
import threading
import time


class MetricsStore:
    """Tracks per-tool reliability/latency and per-workflow run history."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self.data = {"tools": {}, "workflows": []}
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    self.data["tools"] = loaded.get("tools", {})
                    self.data["workflows"] = loaded.get("workflows", [])
            except (OSError, ValueError):
                pass

    def save(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, self.path)

    def record(self, tool_id, success, latency, error=None):
        with self._lock:
            entry = self.data["tools"].setdefault(
                tool_id,
                {"calls": 0, "successes": 0, "failures": 0, "total_latency": 0.0, "last_error": None},
            )
            entry["calls"] += 1
            if success:
                entry["successes"] += 1
            else:
                entry["failures"] += 1
                entry["last_error"] = (error or "unknown")[:300]
            entry["total_latency"] += float(latency)
            self.save()

    def reliability(self, tool_id):
        """Laplace-smoothed success rate in [0, 1]; 0.5 when unknown."""
        entry = self.data["tools"].get(tool_id)
        if not entry or entry["calls"] == 0:
            return 0.5
        return (entry["successes"] + 1.0) / (entry["calls"] + 2.0)

    def avg_latency(self, tool_id):
        entry = self.data["tools"].get(tool_id)
        if not entry or entry["calls"] == 0:
            return None
        return entry["total_latency"] / entry["calls"]

    def calls(self, tool_id):
        entry = self.data["tools"].get(tool_id)
        return entry["calls"] if entry else 0

    def record_workflow(self, run_id, status, step_count, duration, error=None):
        with self._lock:
            self.data["workflows"].append(
                {
                    "run_id": run_id,
                    "status": status,
                    "steps": step_count,
                    "duration": round(float(duration), 3),
                    "error": (error or None),
                    "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                }
            )
            if len(self.data["workflows"]) > 500:
                self.data["workflows"] = self.data["workflows"][-500:]
            self.save()

    def history(self, limit=20):
        return list(reversed(self.data["workflows"]))[:limit]

    def summary(self):
        tools = {}
        for tid, entry in sorted(self.data["tools"].items()):
            tools[tid] = {
                "calls": entry["calls"],
                "reliability": round(self.reliability(tid), 4),
                "avg_latency": round(entry["total_latency"] / entry["calls"], 4) if entry["calls"] else None,
                "last_error": entry["last_error"],
            }
        return {"tools": tools, "history": self.history(10)}
