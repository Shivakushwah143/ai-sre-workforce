"""Durable API/job metadata alongside the independent transaction ledger."""
import json, time
from .store import Store
from .policy import Denied, Role, require_scope, require_approval
SCHEMA='''
CREATE TABLE IF NOT EXISTS runs (
 incident_id TEXT PRIMARY KEY REFERENCES incidents(id), fixture TEXT NOT NULL, query TEXT NOT NULL,
 mode TEXT NOT NULL, stage TEXT NOT NULL, job TEXT NOT NULL, report TEXT, error TEXT,
 attempts INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS traces (
 incident_id TEXT NOT NULL REFERENCES incidents(id), trace_id TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(incident_id,trace_id));
CREATE TABLE IF NOT EXISTS evaluations (
 id INTEGER PRIMARY KEY AUTOINCREMENT, incident_id TEXT NOT NULL UNIQUE REFERENCES incidents(id), payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS eval_inputs_v1 (
 incident_id TEXT PRIMARY KEY REFERENCES incidents(id), snapshot TEXT NOT NULL);
'''
class Runtime(Store):
    def __init__(self,path):
        super().__init__(path)
        with self.tx() as c: c.executescript(SCHEMA)
    def submit(self,p,case,query,mode):
        # One transaction for the incident and job, so a crash cannot leave an orphan.
        import uuid
        from .policy import ACTIONS
        if p.role != Role.INVESTIGATOR or case['expected_action'] not in ACTIONS | {'escalate'} or mode not in ('baseline','improved'): raise Denied('submit denied')
        i=uuid.uuid4().hex; now=time.time()
        with self.tx() as c:
            c.execute('INSERT INTO incidents(id,tenant,requester,service,status,expected_action) VALUES(?,?,?,?,?,?)',(i,p.tenant,p.subject,case['service'],'investigating',case['expected_action']))
            c.execute('INSERT INTO runs(incident_id,fixture,query,mode,stage,job,updated,created) VALUES(?,?,?,?,?,?,?,?)',(i,case['id'],query,mode,'queued','queued',now,now))
            self._audit(c,i,p.subject,'created')
        return i
    def list_runs(self,p):
        with self.tx() as c:
            return [dict(r) for r in c.execute('SELECT i.id,i.service,i.status,r.stage,r.job,r.mode,r.fixture,r.updated FROM incidents i JOIN runs r ON i.id=r.incident_id WHERE i.tenant=? ORDER BY r.created DESC LIMIT 100',(p.tenant,))]
    def get_run(self,i):
        with self.tx() as c:
            row=c.execute('SELECT r.*,i.tenant,i.requester,i.status FROM runs r JOIN incidents i ON i.id=r.incident_id WHERE r.incident_id=?',(i,)).fetchone()
            if row is None: raise Denied('incident unavailable')
            return dict(row)
    def detail(self,p,i):
        base=self.inspect(p,i); r=self.get_run(i)
        with self.tx() as c:
            traces=[json.loads(x[0]) for x in c.execute('SELECT payload FROM traces WHERE incident_id=? ORDER BY rowid',(i,))]
            e=c.execute('SELECT payload FROM evaluations WHERE incident_id=?',(i,)).fetchone()
        return {**base,'run':{**r,'report':json.loads(r['report']) if r['report'] else None},'traces':traces,'evaluation':json.loads(e[0]) if e else None}
    def update(self,i,**kw):
        if not kw.keys() <= {'stage','job','report','error'}: raise ValueError('invalid update')
        kw={**kw,'updated':time.time()}
        with self.tx() as c: c.execute('UPDATE runs SET '+','.join(k+'=?' for k in kw)+' WHERE incident_id=?',(*kw.values(),i))
    def claim(self):
        with self.tx() as c:
            # One worker process; transactional claim even if concurrent calls occur.
            row=c.execute("SELECT incident_id FROM runs WHERE job='queued' ORDER BY created LIMIT 1").fetchone()
            if not row: return None
            i=row[0]; c.execute("UPDATE runs SET job='running',attempts=attempts+1,updated=? WHERE incident_id=?",(time.time(),i)); return i
    def recover(self):
        with self.tx() as c:
            c.execute("UPDATE runs SET job=CASE WHEN attempts<3 THEN 'queued' ELSE 'failed' END,error='Interrupted process; resume from checkpoint',updated=? WHERE job='running'",(time.time(),))
            # approval transaction may have committed before job requeue
            c.execute("UPDATE runs SET job='queued' WHERE job='waiting' AND incident_id IN (SELECT id FROM incidents WHERE status IN ('approved','rejected'))")
    def requeue(self,p,i):
        with self.tx() as c:
            row=self._get(c,i); require_scope(p,row['tenant'])
            if p.role!=Role.INVESTIGATOR or p.subject!=row['requester']: raise Denied('resume denied')
            r=c.execute('SELECT job,attempts FROM runs WHERE incident_id=?',(i,)).fetchone()
            if not r or r['job']!='failed' or r['attempts']>=3: raise Denied('not resumable or retry budget exhausted')
            c.execute("UPDATE runs SET job='queued',error=NULL WHERE incident_id=?",(i,))
    def decide_bound(self,p,i,digest,approve):
        # The approval decision and job transition must commit together.
        with self.tx() as c:
            row=self._get(c,i); require_scope(p,row['tenant']); proposal=self._proposal(row)
            require_approval(p,proposal,row['requester'])
            job=c.execute('SELECT job,updated FROM runs WHERE incident_id=?',(i,)).fetchone()
            if (job is None or job['job']!='waiting' or row['status']!='awaiting_approval'
                    or proposal.digest()!=digest or type(approve) is not bool):
                raise Denied('stale or invalid approval')
            c.execute('UPDATE incidents SET status=?,approval_digest=?,approved_by=? WHERE id=?',
                      ('approved' if approve else 'rejected',digest if approve else None,p.subject,i))
            self._audit(c,i,p.subject,'approved' if approve else 'rejected')
            c.execute("UPDATE runs SET job='queued',error=NULL,updated=? WHERE incident_id=?",(time.time(),i))
            return max(0,(time.time()-job['updated'])*1000)
    def propose_once(self,p,i,action):
        with self.tx() as c:
            row=self._get(c,i); require_scope(p,row['tenant'])
            if row['requester']!=p.subject or p.role!=Role.INVESTIGATOR: raise Denied('proposal denied')
            if row['status']!='investigating':
                proposal=self._proposal(row)
                if proposal.action!=action: raise Denied('proposal replay mismatch')
                return proposal
        return self.propose(p,i,action)
    def save_trace(self,i,data):
        with self.tx() as c: c.execute('INSERT INTO traces VALUES(?,?,?) ON CONFLICT(incident_id,trace_id) DO UPDATE SET payload=excluded.payload',(i,data['trace_id'],json.dumps(data)))
    def save_eval(self,i,data,snapshot=None):
        with self.tx() as c:
            c.execute('INSERT INTO evaluations(incident_id,payload) VALUES(?,?) ON CONFLICT(incident_id) DO UPDATE SET payload=excluded.payload',(i,json.dumps(data)))
            if snapshot is not None:
                c.execute('INSERT INTO eval_inputs_v1 VALUES(?,?) ON CONFLICT(incident_id) DO UPDATE SET snapshot=excluded.snapshot',(i,json.dumps(snapshot)))
