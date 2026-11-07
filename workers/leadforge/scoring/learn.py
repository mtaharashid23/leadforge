"""Feedback learning (spec §10): keep / maybe / reject labels → per-feature weights → score adjustment.

Each feature's weight is its smoothed log-odds of "good" against the workspace's own baseline, so a
feature nearly every lead has (Google Maps source, a website) learns ~0 and only telling features move
the score. A maybe counts half good and half bad. With fewer than MIN_CONTRAST good or bad examples there
is nothing to contrast and no model is built (it learned the opposite of the user before: held-out AUC
0.37 with 0 rejects; 0.70 with this rule):
    p      = (G + 1) / (G + R + 2)          G = keep + ½·maybe, R = reject + ½·maybe, over all labels
    odds(x, y) = log((x + 2p) / (y + 2(1 − p)))
    w(f)   = odds(g, r) − odds(G, R)          g, r = the same counts over the leads that have f
A lead's adjustment = clamp(2 · Σ w, −10, +10), active once a model has MIN_LABELS labels. The model
for a search's profile is used when it has enough labels, otherwise the whole-workspace model.
A category word is only *suggested* as an exclusion (≥ 3 rejects, 0 keeps); the user decides.
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from typing import Any

MIN_LABELS = 5
MIN_CONTRAST = 2  # good and bad examples each (maybes count half)
SCALE = 2.0
CAP = 10.0
EXCLUDE_MIN_REJECTS = 3
_STOP = {"and", "the", "store", "shop", "service", "services", "center", "centre", "company"}


def features(biz: dict[str, Any], sources: list[str]) -> list[str]:
    """Explainable features of a lead (shared by learning and scoring)."""
    out: list[str] = []
    words: list[str] = []
    for c in [biz.get("primary_category") or "", *(biz.get("categories") or [])]:
        for w in re.findall(r"[a-z]{3,}", c.lower()):
            if w not in _STOP and w not in words:
                words.append(w)
    out += [f"cat:{w}" for w in words[:5]]
    if biz.get("website"):
        out.append("site:yes")
    elif biz.get("enrich_note") == "no website":
        out.append("site:none")
    for t in biz.get("tech") or []:
        if t.get("category") in ("cms", "builder", "ecommerce"):
            out.append(f"tech:{t['name'].lower()}")
    if biz.get("site_audit"):
        out.append("booking:yes" if any(t.get("category") == "booking" for t in biz.get("tech") or []) else "booking:no")
    r = biz.get("rating")
    out.append("rating:none" if r is None else "rating:low" if float(r) < 3.5 else "rating:mid" if float(r) < 4.3 else "rating:high")
    out += [f"src:{s}" for s in sorted(set(sources))]
    if biz.get("email_verdict") in ("valid", "valid_soft", "likely_valid"):
        out.append("email:yes")
    return out


PRIOR_WEIGHT = 2.0  # pseudo-labels pulling a rarely seen feature towards the baseline


def weights(rows: list[tuple[str, list[str]]]) -> dict[str, float]:
    counts: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])  # good (keep + ½ maybe), reject
    total_good = total_bad = 0.0
    for label, feats in rows:
        good, bad = {"keep": (1.0, 0.0), "maybe": (0.5, 0.5), "reject": (0.0, 1.0)}[label]
        total_good += good
        total_bad += bad
        for f in set(feats):
            counts[f][0] += good
            counts[f][1] += bad
    if min(total_good, total_bad) < MIN_CONTRAST:
        return {}  # all keeps (or all rejects): nothing to learn the difference from
    p = (total_good + 1) / (total_good + total_bad + 2)
    a = PRIOR_WEIGHT

    def odds(good: float, bad: float) -> float:
        return math.log((good + a * p) / (bad + a * (1 - p)))

    base = odds(total_good, total_bad)
    return {f: round(odds(g, r) - base, 4) for f, (g, r) in counts.items()}


def adjustment(feats: list[str], w: dict[str, float]) -> tuple[float, list[tuple[str, float]]]:
    contrib = [(f, w[f]) for f in feats if f in w and abs(w[f]) >= 0.05]
    total = max(-CAP, min(CAP, SCALE * sum(v for _, v in contrib)))
    top = sorted(contrib, key=lambda fv: -abs(fv[1]))[:3]
    return round(total, 1), top


def suggested_exclusions(rows: list[tuple[str, list[str]]]) -> list[str]:
    keep, reject = defaultdict(int), defaultdict(int)
    for label, feats in rows:
        for f in set(feats):
            if f.startswith("cat:"):
                (keep if label == "keep" else reject if label == "reject" else defaultdict(int))[f[4:]] += 1
    return sorted(w for w, n in reject.items() if n >= EXCLUDE_MIN_REJECTS and keep.get(w, 0) == 0)


def changes(old: dict[str, float], new: dict[str, float], top: int = 5) -> list[dict]:
    """Biggest weight moves since the previous model, for the "what changed" note."""
    keys = set(old) | set(new)
    moves = [(k, round(new.get(k, 0.0) - old.get(k, 0.0), 3)) for k in keys]
    return [{"feature": k, "delta": d, "weight": new.get(k, 0.0)} for k, d in sorted(moves, key=lambda kd: -abs(kd[1]))[:top] if d]


def business_sources(conn, business_id: int) -> list[str]:
    return [r["source"] for r in conn.execute(
        """SELECT DISTINCT sr.source FROM business_sources bs JOIN source_records sr ON sr.id = bs.source_record_id
            WHERE bs.business_id = %s""", (business_id,))]


def train(conn, workspace_id: int, profile_id: int | None) -> dict:
    """Recompute one model (profile_id None = whole workspace) and store it."""
    where = "AND f.profile_id = %s" if profile_id else ""
    args = (workspace_id, profile_id) if profile_id else (workspace_id,)
    rows = []
    for r in conn.execute(f"""SELECT f.label, b.* FROM lead_feedback f JOIN businesses b ON b.id = f.business_id
                               WHERE f.workspace_id = %s {where}""", args).fetchall():
        rows.append((r["label"], features(dict(r), business_sources(conn, r["id"]))))
    new = weights(rows)
    key = profile_id or 0
    prev = conn.execute("SELECT weights FROM feedback_models WHERE workspace_id = %s AND profile_id = %s", (workspace_id, key)).fetchone()
    model = {"labels": len(rows), "weights": new, "changes": changes(prev["weights"] if prev else {}, new),
             "suggested_exclusions": suggested_exclusions(rows)}
    conn.execute(
        """INSERT INTO feedback_models (workspace_id, profile_id, labels, weights, changes, suggested_exclusions, updated_at)
           VALUES (%s, %s, %s, %s, %s, %s, now())
           ON CONFLICT (workspace_id, profile_id) DO UPDATE SET labels = EXCLUDED.labels, weights = EXCLUDED.weights,
               changes = EXCLUDED.changes, suggested_exclusions = EXCLUDED.suggested_exclusions, updated_at = now()""",
        (workspace_id, key, model["labels"], json.dumps(new), json.dumps(model["changes"]), json.dumps(model["suggested_exclusions"])),
    )
    return model


def model_for(conn, workspace_id: int, profile_id: int | None) -> dict | None:
    """Profile model when it has enough labels, else the workspace model, else None."""
    for key in ([profile_id] if profile_id else []) + [0]:
        row = conn.execute("SELECT labels, weights FROM feedback_models WHERE workspace_id = %s AND profile_id = %s",
                           (workspace_id, key)).fetchone()
        if row and row["labels"] >= MIN_LABELS and row["weights"]:
            return {"labels": row["labels"], "weights": row["weights"], "scope": "profile" if key else "workspace"}
    return None
