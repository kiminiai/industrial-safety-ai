"""Bounded maintenance actions. Never infer that a draft or safety action completed."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update
from .db import now
from . import tables as t


def recover_stale_drafts(db, *, older_than_minutes=10, apply=False, workers_stopped=False):
    """After an actual worker crash, an operator may mark stale runs FAILED.

    A dry run returns counts only. Apply requires all workers to be stopped;
    never automatically retry a potentially billed or still-running model call.
    """
    if isinstance(older_than_minutes, bool) or not 5 <= older_than_minutes <= 10080:
        raise ValueError('Stale threshold must be 5..10080 minutes.')
    if apply and not workers_stopped:
        raise ValueError('Stop backend workers before applying stale-run recovery.')
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)).isoformat()
    condition = (t.ai_runs.c.status == 'running') & (t.ai_runs.c.created_at < cutoff)
    with db.session(write=apply, exclusive=apply) as c:
        ids = [r[0] for r in c.execute(select(t.ai_runs.c.run_id).where(condition))]
        if apply and ids:
            c.execute(update(t.ai_runs).where(condition).values(status='failed', error_code='WORKER_INTERRUPTED'))
    return {'mode': 'applied' if apply else 'dry_run', 'cutoff_utc': cutoff,
            'matched': len(ids), 'changed': len(ids) if apply else 0,
            'new_status': 'failed', 'automatically_retried': False}
