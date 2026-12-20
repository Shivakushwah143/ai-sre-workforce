"""Local SQLite simulation ledger: atomic approvals and idempotent effects.

Provisional, framework-independent adapter; not LangGraph checkpointing.
"""
from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import time
import uuid
from .policy import Principal, Proposal, Role, Denied, require_scope, require_approval, ACTIONS

SCHEMA = '''
CREATE TABLE IF NOT EXISTS incidents (
 id TEXT PRIMARY KEY, tenant TEXT NOT NULL, requester TEXT NOT NULL,
 service TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
 status TEXT NOT NULL CHECK(status IN ('investigating','awaiting_approval','approved','rejected','remediated')),
 action TEXT, approval_digest TEXT, approved_by TEXT,
 expected_action TEXT NOT NULL, simulated_healthy INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS receipts (
 incident_id TEXT NOT NULL REFERENCES incidents(id), digest TEXT NOT NULL,
 result TEXT NOT NULL, PRIMARY KEY(incident_id,digest)
);
CREATE TABLE IF NOT EXISTS audit (
 id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL,
 actor TEXT NOT NULL, event TEXT NOT NULL, at REAL NOT NULL
);
'''

class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self.tx() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        c = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            c.execute('PRAGMA foreign_keys=ON')
            c.execute('BEGIN IMMEDIATE')
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    @staticmethod
    def _get(c, incident_id):
        row = c.execute('SELECT * FROM incidents WHERE id=?', (incident_id,)).fetchone()
        if row is None:
            raise Denied('incident unavailable')
        return row

    @staticmethod
    def _audit(c, incident_id, actor, event):
        c.execute('INSERT INTO audit(incident_id,actor,event,at) VALUES (?,?,?,?)', (incident_id,actor,event,time.time()))

    def create(self, p: Principal, service: str, expected_action: str) -> str:
        # expected_action is supplied by trusted simulation fixture, never model/user.
        require_scope(p, p.tenant)
        if p.role != Role.INVESTIGATOR or expected_action not in ACTIONS or not service or len(service)>100:
            raise Denied('invalid incident')
        i = uuid.uuid4().hex
        with self.tx() as c:
            c.execute('INSERT INTO incidents(id,tenant,requester,service,status,expected_action) VALUES(?,?,?,?,?,?)', (i,p.tenant,p.subject,service,'investigating',expected_action))
            self._audit(c,i,p.subject,'created')
        return i

    def propose(self, p: Principal, incident_id: str, action: str) -> Proposal:
        with self.tx() as c:
            row = self._get(c, incident_id)
            require_scope(p,row['tenant'])
            if p.role != Role.INVESTIGATOR or p.subject != row['requester'] or action not in ACTIONS or row['status'] != 'investigating':
                raise Denied('proposal denied')
            proposal = Proposal(incident_id,row['tenant'],action,row['service'],row['revision'])
            c.execute("UPDATE incidents SET action=?,status='awaiting_approval' WHERE id=?", (action,incident_id))
            self._audit(c,incident_id,p.subject,'proposed')
            return proposal

    def decide(self, p: Principal, proposal: Proposal, approve: bool) -> None:
        with self.tx() as c:
            row = self._get(c,proposal.incident_id)
            require_scope(p,row['tenant'])
            require_approval(p,proposal,row['requester'])
            if row['status'] != 'awaiting_approval' or self._proposal(row) != proposal or type(approve) is not bool:
                raise Denied('stale or invalid approval')
            c.execute('UPDATE incidents SET status=?,approval_digest=?,approved_by=? WHERE id=?', ('approved' if approve else 'rejected',proposal.digest() if approve else None,p.subject,proposal.incident_id))
            self._audit(c,proposal.incident_id,p.subject,'approved' if approve else 'rejected')

    @staticmethod
    def _proposal(row):
        return Proposal(row['id'],row['tenant'],row['action'],row['service'],row['revision'])

    def remediate(self, p: Principal, proposal: Proposal) -> dict:
        # Only local simulation state changes; no shell, external system or LLM authority.
        with self.tx() as c:
            row = self._get(c,proposal.incident_id)
            require_scope(p,row['tenant'])
            if p.role != Role.INVESTIGATOR or p.subject != row['requester'] or proposal.action not in ACTIONS or self._proposal(row) != proposal or row['approval_digest'] != proposal.digest() or not row['approved_by']:
                raise Denied('remediation denied')
            existing = c.execute('SELECT result FROM receipts WHERE incident_id=? AND digest=?',(proposal.incident_id,proposal.digest())).fetchone()
            if existing:
                return json.loads(existing['result'])
            if row['status'] != 'approved':
                raise Denied('approval required')
            healthy = proposal.action == row['expected_action']
            result = {'receipt_id':uuid.uuid4().hex,'simulated':True,'healthy':healthy,'action':proposal.action}
            c.execute("UPDATE incidents SET status='remediated',simulated_healthy=? WHERE id=?",(int(healthy),proposal.incident_id))
            c.execute('INSERT INTO receipts VALUES (?,?,?)',(proposal.incident_id,proposal.digest(),json.dumps(result)))
            self._audit(c,proposal.incident_id,p.subject,'simulated_remediation')
            return result

    def inspect(self, p: Principal, incident_id: str) -> dict:
        with self.tx() as c:
            row = self._get(c,incident_id)
            require_scope(p,row['tenant'])
            if p.role not in (Role.INVESTIGATOR, Role.APPROVER):
                raise Denied('read denied')
            data = dict(row)
            del data['expected_action']
            data['audit'] = [dict(r) for r in c.execute('SELECT actor,event,at FROM audit WHERE incident_id=? ORDER BY id',(incident_id,))]
            return data
