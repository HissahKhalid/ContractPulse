"""Durable JSON run records, one worker by design. SQLite or PostgreSQL."""
import sqlite3,json,threading,time
from pathlib import Path
from contextlib import contextmanager

class Store:
    def __init__(self,url):
        self.url=url; self.lock=threading.RLock()
        self.pg=url.startswith(("postgresql://","postgres://"))
        if not self.pg and not url.startswith("sqlite:///"): raise ValueError("Use SQLite or PostgreSQL DATABASE_URL")
        self.path=url.removeprefix("sqlite:///")
        if not self.pg: Path(self.path).parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            self.execute(c,"CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, owner TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, data TEXT NOT NULL)")
            self.execute(c,"CREATE TABLE IF NOT EXISTS quota (day TEXT PRIMARY KEY, calls INTEGER NOT NULL)")
    @contextmanager
    def connect(self):
        with self.lock:
            if self.pg:
                import psycopg
                c=psycopg.connect(self.url)
            else:
                c=sqlite3.connect(self.path,timeout=10)
            try:
                yield c
                c.commit()
            except Exception:
                c.rollback(); raise
            finally: c.close()
    def execute(self,c,sql,args=()):
        return c.execute(sql.replace("?","%s") if self.pg else sql,args)
    def save(self,run):
        with self.connect() as c:
            self.execute(c,"INSERT INTO runs(id,owner,created,data) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
              (run["run_id"],run["owner"],run["created_epoch"],json.dumps(run,ensure_ascii=False)))
    def get(self,rid,owner=None):
        with self.connect() as c:
            row=self.execute(c,"SELECT data FROM runs WHERE id=?"+(" AND owner=?" if owner else ""), (rid,owner) if owner else (rid,)).fetchone()
        return json.loads(row[0]) if row else None
    def list(self,owner):
        with self.connect() as c:
            rows=self.execute(c,"SELECT data FROM runs WHERE owner=? ORDER BY created DESC LIMIT 50",(owner,)).fetchall()
        return [json.loads(r[0]) for r in rows]
    def recent_count(self,owner):
        with self.connect() as c:
            return self.execute(c,"SELECT COUNT(*) FROM runs WHERE owner=? AND created>?",(owner,time.time()-3600)).fetchone()[0]
    def claim_call(self,day,maximum):
        with self.connect() as c:
            self.execute(c,"INSERT INTO quota(day,calls) VALUES(?,0) ON CONFLICT(day) DO NOTHING",(day,))
            result=self.execute(c,"UPDATE quota SET calls=calls+1 WHERE day=? AND calls<?",(day,maximum))
            return result.rowcount==1
