"""Adaptive revision plan.

Scheduling (how many minutes, which day) is a small optimisation problem,
so it's done in code: deterministic, testable, never "forgets" a topic.
The LLM only writes the short "what to focus on" note per topic.

Rules
  * Time is split in proportion to priority = (1 - accuracy) x weightage.
  * Strong topics only get a short review if there's time to spare.
  * Big blocks are split into Learn (day N) and Review (a later day): spacing
    beats cramming.
  * A re-test slot is reserved at the end; taking it updates the plan.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db_models import StudyPlan, User
from .diagnosis import gap_report
from .providers.llm import get_llm
from .rag_engine import retrieve
from .schemas import LLMFocusNotes

log = logging.getLogger(__name__)

SLOT = 15          # minutes; everything is rounded to this
MIN_BLOCK = 30
MAX_SESSION = 90
RETEST_MIN = 30
KIND = {"Weak": "Deep revision", "Untested": "First pass + self-test", "Medium": "Targeted practice", "Strong": "Quick review"}


def _round(m: float) -> int:
    return int(SLOT * round(m / SLOT))


def allocate(topics: list[dict], total_minutes: int) -> tuple[dict[int, int], list[str]]:
    """Return minutes per topic_id and names of topics that didn't fit."""
    focus = [t for t in topics if t["status"] != "Strong"]
    strong = [t for t in topics if t["status"] == "Strong"]
    focus.sort(key=lambda t: -t["priority"])

    # Keep up to 10% for quick reviews of strong topics.
    review_budget = min(len(strong) * SLOT, _round(total_minutes * 0.10)) if focus else total_minutes
    main_budget = total_minutes - review_budget

    alloc: dict[int, int] = {}
    dropped: list[str] = []
    # Drop lowest-priority topics until every remaining one gets at least MIN_BLOCK.
    while focus and len(focus) * MIN_BLOCK > main_budget:
        dropped.append(focus.pop()["name"])
    weights = {t["topic_id"]: max(t["priority"], 0.05) for t in focus}
    wsum = sum(weights.values()) or 1.0
    for t in focus:
        alloc[t["topic_id"]] = max(MIN_BLOCK, _round(main_budget * weights[t["topic_id"]] / wsum))
    # Fix rounding drift: trim from the lowest priority, add leftovers to the top one.
    over = sum(alloc.values()) - main_budget
    for t in reversed(focus):
        while over > 0 and alloc[t["topic_id"]] - SLOT >= MIN_BLOCK:
            alloc[t["topic_id"]] -= SLOT
            over -= SLOT
    if focus and over < 0:
        alloc[focus[0]["topic_id"]] += _round(-over) if -over >= SLOT else 0

    remaining = total_minutes - sum(alloc.values())
    for t in sorted(strong, key=lambda t: t["accuracy"] or 0):
        if remaining >= SLOT:
            alloc[t["topic_id"]] = SLOT
            remaining -= SLOT
    return alloc, dropped


def _sessions_for(topic: dict, minutes: int, days: int) -> list[dict]:
    if topic["status"] != "Strong" and minutes >= 60 and days >= 2:
        learn = _round(minutes * 0.65)
        parts = [("learn", learn), ("review", minutes - learn)]
    else:
        parts = [("learn" if topic["status"] != "Strong" else "review", minutes)]
    out = []
    for phase, m in parts:
        while m > 0:  # cap session length
            chunk = min(m, MAX_SESSION)
            out.append({"phase": phase, "minutes": chunk})
            m -= chunk
    return out


def schedule(topics: list[dict], days: int, hours_per_day: float, start: date) -> dict:
    day_cap = _round(hours_per_day * 60)
    total = day_cap * days
    retest_days = sorted({days - 1} | ({math.ceil(days / 2) - 1} if days >= 4 else set()))
    retest_days = [d for d in retest_days if day_cap >= 2 * RETEST_MIN]
    remaining = [day_cap] * days
    for d in retest_days:
        remaining[d] -= RETEST_MIN

    alloc, dropped = allocate(topics, sum(remaining))
    by_id = {t["topic_id"]: t for t in topics}
    order = sorted(alloc, key=lambda tid: (by_id[tid]["status"] == "Strong", -by_id[tid]["priority"]))
    plan_days: list[list[dict]] = [[] for _ in range(days)]

    used: list[dict[int, int]] = [{} for _ in range(days)]  # minutes per topic per day

    def place(entry: dict, earliest: int) -> int:
        """First-fit from `earliest`, at most MAX_SESSION min of one topic per day
        (forces interleaving). Splits across days if needed. Returns last day used."""
        need, last, tid = entry["minutes"], earliest, entry["topic_id"]
        for capped in (True, False):  # 2nd pass ignores the per-topic cap if we're out of room
            day_range = list(range(earliest, days)) + list(range(0, earliest))
            for d in day_range:
                room = remaining[d]
                if capped:
                    room = min(room, MAX_SESSION - used[d].get(tid, 0))
                if room < SLOT:
                    continue
                take = min(need, room)
                plan_days[d].append({**entry, "minutes": take})
                remaining[d] -= take
                used[d][tid] = used[d].get(tid, 0) + take
                need -= take
                last = max(last, d) if d >= earliest else last
                if need <= 0:
                    return last
        return last

    for tid in order:
        t = by_id[tid]
        base = {
            "topic_id": tid, "topic": t["name"], "status": t["status"], "kind": KIND[t["status"]],
            "focus": t.get("focus", ""), "read_from": t.get("read_from", []),
        }
        learn_day = 0
        for s in _sessions_for(t, alloc[tid], days):
            earliest = learn_day + 1 if s["phase"] == "review" and days > 1 else 0
            if s["phase"] == "review" and t["status"] == "Strong":
                earliest = 0
            last = place({**base, "phase": s["phase"], "minutes": s["minutes"]}, min(earliest, days - 1))
            if s["phase"] == "learn":
                learn_day = last

    for d in retest_days:
        plan_days[d].append({
            "topic_id": None, "topic": "Re-take diagnostic quiz", "status": "Retest", "kind": "Check progress",
            "phase": "retest", "minutes": RETEST_MIN,
            "focus": "Take a 'weak topics' quiz. Your gap report and this plan update automatically.", "read_from": [],
        })

    out_days = []
    for i, sessions in enumerate(plan_days):
        # merge consecutive fragments of the same topic/phase
        merged: list[dict] = []
        for s in sessions:
            if merged and merged[-1]["topic_id"] == s["topic_id"] and merged[-1]["phase"] == s["phase"] and s["topic_id"]:
                merged[-1]["minutes"] += s["minutes"]
            else:
                merged.append(dict(s))
        out_days.append({
            "day": i + 1, "date": (start + timedelta(days=i)).isoformat(),
            "total_minutes": sum(s["minutes"] for s in merged), "sessions": merged,
        })
    return {
        "start_date": start.isoformat(), "days": days, "hours_per_day": hours_per_day,
        "total_minutes": total, "scheduled_minutes": sum(d["total_minutes"] for d in out_days),
        "not_scheduled": dropped, "schedule": out_days,
    }


# ---------------------------------------------------------------------------
# Focus notes (LLM or template) + where to read (retrieval)
# ---------------------------------------------------------------------------

def _focus_notes(topics: list[dict]) -> dict[int, str]:
    notes: dict[int, str] = {}
    targets = [t for t in topics if t["status"] != "Strong"]
    if get_llm() and targets:
        try:
            data = [{"topic_id": t["topic_id"], "topic": t["name"], "status": t["status"], "diagnosis": t["reason"],
                     "missed_concepts": t["missed_concepts"], "subtopics": t["subtopics"]} for t in targets]
            prompt = ("For each topic write a study focus note (max 25 words): what exactly to revise and how to "
                      "check understanding, based only on the diagnosis data. Imperative voice.\n\n"
                      f"DATA\n{json.dumps(data, indent=1)}")
            res = get_llm().generate_json(prompt, LLMFocusNotes, temperature=0.3)
            notes = {n.topic_id: n.focus.strip() for n in res.notes}
        except Exception as exc:
            log.warning("LLM focus notes failed: %s", exc)
    for t in topics:
        if t["topic_id"] in notes:
            continue
        if t["missed_concepts"]:
            notes[t["topic_id"]] = f"Re-read and self-test on: {', '.join(t['missed_concepts'][:3])}."
        elif t["status"] == "Strong":
            notes[t["topic_id"]] = "Skim your notes and recall key points from memory."
        elif t["subtopics"]:
            notes[t["topic_id"]] = f"Cover: {', '.join(t['subtopics'][:3])}. Then try 3 questions without notes."
        else:
            notes[t["topic_id"]] = "Read the section, then explain it aloud without notes."
    return notes


def _diff(old: dict | None, new: dict) -> dict:
    if not old:
        return {}

    def mins(p: dict) -> dict[str, int]:
        acc: dict[str, int] = {}
        for d in p["schedule"]:
            for s in d["sessions"]:
                if s["topic_id"]:
                    acc[s["topic"]] = acc.get(s["topic"], 0) + s["minutes"]
        return acc

    a, b = mins(old), mins(new)
    changed = [{"topic": k, "from": a[k], "to": b[k]} for k in a.keys() & b.keys() if a[k] != b[k]]
    return {
        "removed": sorted(a.keys() - b.keys()),
        "added": sorted(b.keys() - a.keys()),
        "changed": sorted(changed, key=lambda c: c["to"] - c["from"]),
    }


def create_plan(db: Session, user: User, days: int | None = None, hours_per_day: float | None = None,
                trigger: str = "manual") -> StudyPlan:
    today = date.today()
    if days is not None:
        user.exam_date = today + timedelta(days=days)
    if hours_per_day is not None:
        user.hours_per_day = hours_per_day
    if not user.exam_date or not user.hours_per_day:
        raise ValueError("Set days left and hours per day first.")
    days_left = max(1, (user.exam_date - today).days)

    report = gap_report(db, user.id)
    topics = report["topics"]
    if not topics:
        raise ValueError("No topics yet. Upload a syllabus first.")
    notes = _focus_notes(topics)
    for t in topics:
        t["focus"] = notes.get(t["topic_id"], "")
        # Retrieval only (no LLM): point the student at the exact pages to read.
        t["read_from"] = list(dict.fromkeys(
            c.citation for c in retrieve(user.id, f"{t['name']}: {', '.join(t['subtopics'])}", k=2)
        ))
    plan = schedule(topics, days_left, user.hours_per_day, today)
    plan["based_on_attempt"] = report["attempts"]
    plan["status_counts"] = report["counts"]

    prev = db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id).order_by(StudyPlan.version.desc()).limit(1))
    version = (db.scalar(select(func.max(StudyPlan.version)).where(StudyPlan.user_id == user.id)) or 0) + 1
    sp = StudyPlan(user_id=user.id, version=version, trigger=trigger, days=days_left,
                   hours_per_day=user.hours_per_day, plan=plan, diff=_diff(prev.plan if prev else None, plan))
    db.add(sp)
    db.commit()
    db.refresh(sp)
    return sp

