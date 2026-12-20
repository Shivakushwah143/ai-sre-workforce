import React, {useEffect, useState} from 'react';

const dimensions = ['correctness', 'faithfulness', 'remediation'];
const number = value => value == null ? 'Unavailable' : Number(value).toFixed(2);
const percent = value => value == null ? 'Unavailable' : `${(100 * value).toFixed(1)}%`;

function Scores({grade}) {
  return <dl className="grid grid-cols-3 gap-2">
    {dimensions.map(key => <div key={key}><dt className="muted capitalize">{key}</dt><dd>{grade[key]} / 2</dd></div>)}
  </dl>;
}

function Review({api, job, refresh}) {
  const [snapshot, setSnapshot] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [completed, setCompleted] = useState(false);
  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const grade = Object.fromEntries(dimensions.map(key => [key, Number(form.get(key))]));
    grade.rationale = form.get('rationale').trim();
    grade.evidence_ids = form.getAll('evidence');
    setBusy(true);
    setError('');
    try {
      await api(`/evaluation/jobs/${job.id}/reviews`, {grade, dataset_candidate: form.has('candidate')});
      setCompleted(true);
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }
  if (completed) return <p role="status">Review recorded.</p>;
  return <div className="space-y-2">
    {error && <p role="alert" className="error">{error}</p>}
    {!snapshot ? <button onClick={async () => {
      try { setError(''); setSnapshot(await api(`/evaluation/jobs/${job.id}`)); }
      catch (err) { setError(err.message); }
    }}>Open expert review</button> : <form className="space-y-3" onSubmit={submit}>
      <p><strong>Investigation:</strong> {snapshot.report.cause}. {snapshot.report.explanation}</p>
      <p><strong>Reference:</strong> {snapshot.reference.cause} · {snapshot.reference.action}</p>
      <p>Proposed action: {snapshot.report.action} · Citations: {snapshot.report.evidence_ids.join(', ') || 'None'}</p>
      <fieldset className="space-y-2">
        <legend>Cite supporting evidence</legend>
        {snapshot.evidence.map(record => <label key={record.id} className="block">
          <input className="w-auto mr-2" type="checkbox" name="evidence" value={record.id}/> {record.id} · {record.text}
        </label>)}
      </fieldset>
      <div className="grid sm:grid-cols-3 gap-2">
        {dimensions.map(key => <label key={key} className="capitalize">{key}
          <select aria-label={key} name={key} defaultValue="" required>
            <option value="" disabled>Choose score</option>
            <option value="0">0 · Wrong or unsupported</option>
            <option value="1">1 · Partial or uncertain</option>
            <option value="2">2 · Correct</option>
          </select>
        </label>)}
      </div>
      <label className="block">Review annotation<textarea name="rationale" rows={3} maxLength={1000} required/></label>
      <label className="block"><input className="w-auto mr-2" type="checkbox" name="candidate"/> Flag for golden dataset curation</label>
      <button disabled={busy} className="primary">Record review</button>
    </form>}
  </div>;
}

export default function Evaluation({api, me}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const refresh = React.useCallback(async () => {
    try { setData(await api('/evaluation')); setError(''); }
    catch (err) { setError(err.message); }
  }, [api]);
  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 5000);
    return () => clearInterval(timer);
  }, [refresh]);
  return <div className="space-y-5">
    {error && <p role="alert" className="error">{error}</p>}
    {!data ? <p role="status">{error ? 'Evaluation unavailable.' : 'Loading evaluation…'}</p> : <>
      <section className="panel space-y-3">
        <h2>Online evaluation</h2>
        <p>{data.model} · {data.rubric} · {percent(data.sample_rate)} sampling</p>
        <dl className="grid grid-cols-2 md:grid-cols-6 gap-3">
          {['queued', 'running', 'done', 'failed', 'unavailable', 'skipped'].map(key =>
            <div className="tile" key={key}><dt className="capitalize muted">{key}</dt><dd>{data.counts[key] ?? 0}</dd></div>)}
        </dl>
        <p>Recent quality {number(data.quality.recent_mean)} / 2 · Drift {number(data.quality.drift_delta)}
          {data.quality.drift_alert && ' · Quality drop detected'}</p>
      </section>
      <section className="panel space-y-3">
        <h2>Expert review and calibration</h2>
        {dimensions.map(key => <p key={key} className="capitalize">{key} · {data.agreement[key].n} paired reviews ·
          Agreement {percent(data.agreement[key].exact_agreement)} · Mean absolute error {number(data.agreement[key].mean_absolute_error)} · Judge bias {number(data.agreement[key].judge_bias)}</p>)}
        <h3>Recent evaluations and review queue</h3>
        {!data.jobs.length && <p className="muted">No sampled investigations yet.</p>}
        {data.jobs.map(job => <article className="tile space-y-2" key={job.id}>
          <h3>{job.fixture} · {job.status} {job.escalation && `· ${job.escalation.replaceAll('_', ' ')}`}</h3>
          <p className="muted break-all">{job.incident_id} · {job.attempts} attempts {job.error && `· ${job.error}`}</p>
          {job.observation && <p>{job.observation.stage} · {job.observation.trace_count} traces ·
            Active {number(job.observation.active_ms)} ms · {job.observation.total_tokens ?? 'Unavailable'} agent tokens</p>}
          {job.result && <><Scores grade={job.result.grade}/><p>{job.result.grade.rationale}</p>
            <p className="muted">Evidence {job.result.grade.evidence_ids.join(', ') || 'None'}</p></>}
          {job.reviews.map(review => <details key={review.actor}>
            <summary>{review.actor} · {new Date(review.created * 1000).toLocaleString()}
              {review.dataset_candidate && ' · Dataset candidate'}</summary>
            <Scores grade={review.grade}/><p>{review.grade.rationale}</p>
            <p>Evidence {review.grade.evidence_ids.join(', ') || 'None'}</p>
          </details>)}
          {me.role === 'evaluator' && ['done', 'failed'].includes(job.status) &&
            !job.reviews.some(review => review.actor === me.subject) &&
            <Review api={api} job={job} refresh={refresh}/>}
        </article>)}
      </section>
      <section className="panel space-y-3">
        <h2>Reliability, regressions and release gates</h2>
        {!data.suites.length && <p className="muted">No suites recorded in this database.</p>}
        {data.suites.map(({id, status, report}) => <details className="tile" key={id}>
          <summary>{report.dataset} · {report.mode} · {status} · {report.trial_count ?? 0} trials</summary>
          {Object.entries(report.gates || {}).map(([name, pass]) =>
            <p key={name} className="capitalize">{name.replaceAll('_', ' ')} · {pass ? 'Passed' : 'Failed'}</p>)}
          <div className="overflow-x-auto"><table className="w-full text-left text-sm mt-3">
            <caption>Baseline and candidate comparison</caption>
            <thead><tr><th>Mode</th><th>Success</th><th>Evidence recall</th><th>Active p95</th><th>Tokens</th><th>Agent cost USD</th></tr></thead>
            <tbody>{Object.entries(report.comparison || {}).map(([mode, stats]) =>
              <tr key={mode}><th>{mode}</th><td>{percent(stats.task_success_rate)}</td><td>{percent(stats.evidence_recall)}</td>
                <td>{stats.p95_active_ms == null ? 'Unavailable' : `${number(stats.p95_active_ms)} ms`}</td><td>{stats.total_tokens ?? 'Unavailable'}</td>
                <td>{stats.agent_cost_usd == null ? 'Unavailable' : stats.agent_cost_usd.toFixed(6)}</td></tr>)}</tbody>
          </table></div>
          {Object.entries(report.cases || {}).map(([name, modes]) => <details className="mt-2" key={name}>
            <summary>{name}</summary>
            {Object.entries(modes).map(([mode, stats]) => <p key={mode}>{mode} · n={stats.n} · Pass@{stats.k} {percent(stats.pass_at_k)} ·
              Pass^{stats.k} {percent(stats.pass_pow_k)} · Variance {number(stats.success_variance)}
              {Object.entries(stats.failures).map(([reason, count]) => ` · ${reason}: ${count}`)}</p>)}
          </details>)}
        </details>)}
      </section>
    </>}
  </div>;
}
