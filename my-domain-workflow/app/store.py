"""SQLite 저장소: runs, steps, hr_changes. 실행 상태·대화·단계를 모두 저장해 재시작 뒤에도 재개한다."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  run_id TEXT PRIMARY KEY, created_at TEXT, status TEXT, title TEXT, request_text TEXT, ref_date TEXT,
  settings_json TEXT, state_json TEXT, messages_json TEXT, pending_json TEXT, error TEXT,
  employee_id TEXT, duration_ms INTEGER DEFAULT 0, tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0,
  cost_usd REAL DEFAULT 0, llm_calls INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS steps(
  run_id TEXT, idx INTEGER, kind TEXT, name TEXT, reason TEXT, input_json TEXT, output_json TEXT, ok INTEGER,
  started_at TEXT, duration_ms INTEGER, tokens_in INTEGER, tokens_out INTEGER, cost_usd REAL,
  PRIMARY KEY(run_id, idx));
CREATE TABLE IF NOT EXISTS employee_overrides(
  employee_id TEXT PRIMARY KEY, fields_json TEXT, added INTEGER DEFAULT 0, updated_at TEXT);
CREATE TABLE IF NOT EXISTS webhook_events(
  event_id TEXT PRIMARY KEY, run_id TEXT, received_at TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS hr_changes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, employee_id TEXT, created_at TEXT,
  before_json TEXT, after_json TEXT);
"""

_J = ("settings_json", "state_json", "messages_json", "pending_json")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self, path=None):
        self.path = str(path or config.DB_PATH)
        if self.path != ":memory:":
            import pathlib
            pathlib.Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    # ---- runs
    def create_run(self, run_id, request_text, ref_date, settings: dict, title: str):
        with self.lock:
            self.conn.execute(
                "INSERT INTO runs(run_id,created_at,status,title,request_text,ref_date,settings_json,state_json,"
                "messages_json,pending_json) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (run_id, now_iso(), "running", title, request_text, ref_date,
                 json.dumps(_safe_settings(settings), ensure_ascii=False), "{}", "[]", "null"))
            self.conn.commit()

    def update_run(self, run_id, **fields):
        for k in _J:
            short = k[:-5]
            if short in fields:
                fields[k] = json.dumps(fields.pop(short), ensure_ascii=False)
        cols = ",".join(f"{k}=?" for k in fields)
        with self.lock:
            self.conn.execute(f"UPDATE runs SET {cols} WHERE run_id=?", (*fields.values(), run_id))
            self.conn.commit()

    def claim_status(self, run_id, expected: str, new: str) -> bool:
        """status가 expected일 때만 new로 바꾼다(비교·교체가 한 번에). 성공하면 True."""
        with self.lock:
            cur = self.conn.execute("UPDATE runs SET status=? WHERE run_id=? AND status=?", (new, run_id, expected))
            self.conn.commit()
            return cur.rowcount == 1

    def get_run(self, run_id) -> dict | None:
        with self.lock:
            r = self.conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not r:
            return None
        d = dict(r)
        for k in _J:
            d[k[:-5]] = json.loads(d.pop(k) or "null")
        return d

    def list_runs(self) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT r.run_id,r.created_at,r.status,r.title,r.duration_ms,r.tokens_in,r.tokens_out,r.cost_usd,"
                "r.llm_calls,w.source AS trigger FROM runs r LEFT JOIN webhook_events w ON w.run_id=r.run_id "
                "ORDER BY r.created_at DESC, r.rowid DESC").fetchall()
        return [dict(r) for r in rows]

    def webhook_run(self, event_id: str) -> str | None:
        with self.lock:
            row = self.conn.execute("SELECT run_id FROM webhook_events WHERE event_id=?", (event_id,)).fetchone()
        return row[0] if row else None

    def add_webhook_event(self, event_id: str, run_id: str, source: str):
        with self.lock:
            self.conn.execute("INSERT INTO webhook_events(event_id,run_id,received_at,source) VALUES(?,?,?,?)",
                              (event_id, run_id, now_iso(), source))
            self.conn.commit()

    def trigger_of(self, run_id: str) -> str | None:
        with self.lock:
            row = self.conn.execute("SELECT source FROM webhook_events WHERE run_id=?", (run_id,)).fetchone()
        return row[0] if row else None

    def count_runs_on(self, day: str) -> int:
        with self.lock:
            return self.conn.execute("SELECT COUNT(*) FROM runs WHERE created_at LIKE ?", (day + "%",)).fetchone()[0]

    def runs_with_status(self, status) -> list[str]:
        with self.lock:
            return [r[0] for r in self.conn.execute("SELECT run_id FROM runs WHERE status=?", (status,))]

    # ---- steps
    def add_step(self, run_id, kind, name, reason="", input=None, output=None, ok=True, started_at=None,
                 duration_ms=0, tokens_in=0, tokens_out=0, cost_usd=0.0) -> int:
        with self.lock:
            idx = self.conn.execute("SELECT COALESCE(MAX(idx),0)+1 FROM steps WHERE run_id=?", (run_id,)).fetchone()[0]
            self.conn.execute(
                "INSERT INTO steps VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, idx, kind, name, reason or "", json.dumps(input or {}, ensure_ascii=False),
                 json.dumps(output or {}, ensure_ascii=False), 1 if ok else 0, started_at or now_iso(),
                 int(duration_ms), tokens_in, tokens_out, cost_usd))
            self.conn.commit()
        return idx

    def get_steps(self, run_id) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM steps WHERE run_id=? ORDER BY idx", (run_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["input"] = json.loads(d.pop("input_json"))
            d["output"] = json.loads(d.pop("output_json"))
            d["ok"] = bool(d["ok"])
            d.pop("run_id")
            out.append(d)
        return out

    # ---- hr_changes
    def add_hr_change(self, run_id, employee_id, before: dict, after: dict):
        with self.lock:
            self.conn.execute(
                "INSERT INTO hr_changes(run_id,employee_id,created_at,before_json,after_json) VALUES(?,?,?,?,?)",
                (run_id, employee_id, now_iso(), json.dumps(before, ensure_ascii=False),
                 json.dumps(after, ensure_ascii=False)))
            self.conn.commit()

    def last_hr_change(self, employee_id) -> dict | None:
        with self.lock:
            r = self.conn.execute("SELECT * FROM hr_changes WHERE employee_id=? ORDER BY id DESC LIMIT 1",
                                  (employee_id,)).fetchone()
        return json.loads(r["after_json"]) if r else None

    def clear_hr_changes(self) -> int:
        """데모 초기화: 반영 기록(hr_changes)만 지운다. 실행 기록(runs)은 그대로."""
        with self.lock:
            n = self.conn.execute("SELECT COUNT(*) FROM hr_changes").fetchone()[0]
            self.conn.execute("DELETE FROM hr_changes")
            self.conn.commit()
            return n

    # ---- employee_overrides: 원본(data/employees.json) 위에 덧씌우는 수정·추가 직원
    def all_overrides(self) -> dict:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM employee_overrides ORDER BY rowid").fetchall()
        return {r["employee_id"]: {"fields": json.loads(r["fields_json"]), "added": bool(r["added"]),
                                   "updated_at": r["updated_at"]} for r in rows}

    def set_override(self, employee_id: str, fields: dict, added: bool = False):
        with self.lock:
            self.conn.execute(
                "INSERT INTO employee_overrides(employee_id,fields_json,added,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(employee_id) DO UPDATE SET fields_json=excluded.fields_json, added=excluded.added, "
                "updated_at=excluded.updated_at",
                (employee_id, json.dumps(fields, ensure_ascii=False), 1 if added else 0, now_iso()))
            self.conn.commit()

    def delete_override(self, employee_id: str):
        with self.lock:
            self.conn.execute("DELETE FROM employee_overrides WHERE employee_id=?", (employee_id,))
            self.conn.commit()

    def clear_overrides(self) -> int:
        with self.lock:
            n = self.conn.execute("SELECT COUNT(*) FROM employee_overrides").fetchone()[0]
            self.conn.execute("DELETE FROM employee_overrides")
            self.conn.commit()
            return n

    def count_hr_changes(self) -> int:
        with self.lock:
            return self.conn.execute("SELECT COUNT(*) FROM hr_changes").fetchone()[0]


def _safe_settings(s: dict) -> dict:
    """API 키는 어디에도 저장하지 않는다."""
    return {k: v for k, v in (s or {}).items() if k != "api_key"}
