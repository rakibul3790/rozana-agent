"""Aggregate tasks, promises, renewals and pending approvals for today."""
from __future__ import annotations
from datetime import date


def build_daily_brief(core, promise_service, tracker, today: date | None = None) -> dict:
    today = today or date.today()
    tasks = core.list_tasks()
    open_tasks = [t for t in tasks if t.get("status", "open") == "open"]
    due_today, overdue_tasks, upcoming_tasks = [], [], []
    for task in open_tasks:
        due = (task.get("due_at") or "")[:10]
        if not due:
            upcoming_tasks.append(task)
        elif due < today.isoformat():
            overdue_tasks.append(task)
        elif due == today.isoformat():
            due_today.append(task)
        else:
            upcoming_tasks.append(task)
    promises = promise_service.list_promises(today=today)
    promise_alerts = [p for p in promises
                      if p["computed_status"] in ("overdue", "due_soon")]
    overview = tracker.overview()
    renewals = overview["combined"].get("upcoming_renewals", [])
    pending = core.list_proposals(status="pending")
    headline_bits = []
    if overdue_tasks:
        headline_bits.append(f"{len(overdue_tasks)} overdue task(s)")
    if due_today:
        headline_bits.append(f"{len(due_today)} task(s) due today")
    if promise_alerts:
        headline_bits.append(f"{len(promise_alerts)} promise(s) need attention")
    if renewals:
        headline_bits.append(f"{len(renewals)} renewal(s) within 30 days")
    if pending:
        headline_bits.append(f"{len(pending)} proposal(s) waiting for approval")
    return {
        "date": today.isoformat(),
        "headline": "; ".join(headline_bits) or "All clear today. Nothing slips.",
        "due_today": due_today,
        "overdue_tasks": overdue_tasks,
        "upcoming_tasks": upcoming_tasks[:10],
        "promise_alerts": promise_alerts,
        "upcoming_renewals": renewals,
        "renewal_alerts": overview["combined"].get("alerts", []),
        "pending_proposals": pending,
        "counts": {
            "open_tasks": len(open_tasks),
            "due_today": len(due_today),
            "overdue_tasks": len(overdue_tasks),
            "promise_alerts": len(promise_alerts),
            "renewals_30d": len(renewals),
            "pending_proposals": len(pending),
        },
    }
