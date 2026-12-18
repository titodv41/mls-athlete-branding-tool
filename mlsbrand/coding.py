"""Provisional codebook, transparent rule-based suggestions, coder storage, and Cohen's kappa.

The categories are PROVISIONAL starting points informed by Arai et al. (2014, SMR) and Doyle et al.
(2020, EJSM); they are not reproductions of either published instrument.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter

from .config import CODEBOOK_VERSION
from .db import iso, new_id, transaction, utcnow

CODEBOOK: dict[str, dict] = {
    "primary_theme": {
        "values": ["performance", "training", "lifestyle", "appearance", "community", "commercial", "other", "unclear"],
        "definition": "Dominant brand-image dimension communicated by the post (provisional).",
    },
    "secondary_theme": {
        "values": ["", "performance", "training", "lifestyle", "appearance", "community", "commercial", "other", "unclear"],
        "definition": "Optional second dimension; blank if none.",
    },
    "explicit_ad_disclosure": {
        "values": ["yes", "no", "not_assessable"],
        "definition": "Caption/visible text contains an explicit disclosure (#ad, #sponsored, 'paid partnership', etc.).",
    },
    "paid_partnership_marker": {
        "values": ["yes", "no", "not_assessable"],
        "definition": "Instagram's 'Paid partnership' label is visible on the post. Not exposed by Business Discovery; "
                      "requires viewing the permalink.",
    },
    "brand_mention": {
        "values": ["yes", "no", "not_assessable"],
        "definition": "A commercial brand is mentioned, tagged or clearly shown. A tag alone is NOT evidence of payment.",
    },
    "activation_tactic": {
        "values": ["", "discount_code", "link_or_cta", "product_showcase", "event_appearance", "giveaway", "other", "none"],
        "definition": "Observable activation tactic, if any.",
    },
    "sponsorship_level": {
        "values": ["", "individual", "team_club_required", "league", "unclear", "not_applicable"],
        "definition": "Individual endorsement vs club/league-required sponsor exposure (e.g. kit sponsor).",
    },
    "sponsorship_classification": {
        "values": ["confirmed_observable_evidence", "ambiguous", "none_observed", "not_assessable"],
        "definition": "Confirmed only with observable evidence (disclosure, paid-partnership label, or explicit "
                      "statement). Tags/mentions alone are at most 'ambiguous'.",
    },
    "confidence": {"values": ["high", "medium", "low"], "definition": "Coder confidence."},
    "human_review_status": {"values": ["draft", "final", "flag_for_discussion"], "definition": "Coder's status."},
}
NOMINAL_FIELDS = [k for k in CODEBOOK if k not in ("confidence", "human_review_status")]
CODING_FIELDS = list(CODEBOOK) + ["brand_name", "evidence", "notes"]

DISCLOSURE_RE = re.compile(r"(#ad\b|#advert\w*|#sponsored\b|#paidpartnership\b|#spon\b|\bpaid partnership\b|"
                           r"\bsponsored by\b|#partner\b|#ambassador\b|#gifted\b)", re.I)
CODE_RE = re.compile(r"\b(use (my )?code|promo code|discount code|code [A-Z0-9]{3,})\b", re.I)
CTA_RE = re.compile(r"\b(link in (my )?bio|shop now|swipe up|tap the link)\b", re.I)
MENTION_RE = re.compile(r"@([A-Za-z0-9._]{2,30})")


def rule_suggestions(caption: str | None) -> list[dict]:
    """Transparent, auditable suggestions with the exact matched text as evidence.
    Never suggests 'confirmed_observable_evidence'; a human must confirm sponsorship."""
    if not caption:
        return [{"field": "explicit_ad_disclosure", "value": "not_assessable", "rule": "no_caption",
                 "evidence": "no caption stored"}]
    out = []
    m = DISCLOSURE_RE.search(caption)
    if m:
        out.append({"field": "explicit_ad_disclosure", "value": "yes", "rule": "disclosure_regex", "evidence": m.group(0)})
        out.append({"field": "sponsorship_classification", "value": "ambiguous", "rule": "disclosure_needs_human_confirmation",
                    "evidence": f"disclosure text '{m.group(0)}' found — human must verify and decide"})
    mentions = MENTION_RE.findall(caption)
    if mentions:
        out.append({"field": "brand_mention", "value": "candidate", "rule": "mention_regex",
                    "evidence": "mentions: " + ", ".join("@" + x for x in mentions[:10]) + " (may be people/clubs, not brands)"})
    c = CODE_RE.search(caption)
    if c:
        out.append({"field": "activation_tactic", "value": "discount_code", "rule": "code_regex", "evidence": c.group(0)})
    elif (cta := CTA_RE.search(caption)):
        out.append({"field": "activation_tactic", "value": "link_or_cta", "rule": "cta_regex", "evidence": cta.group(0)})
    return out


def refresh_rule_suggestions(conn: sqlite3.Connection, canonical_keys: list[str] | None = None) -> int:
    q = "SELECT canonical_key, caption FROM posts" + (" WHERE canonical_key IN (%s)" % ",".join("?" * len(canonical_keys)) if canonical_keys else "")
    rows = conn.execute(q, canonical_keys or []).fetchall()
    n = 0
    with transaction(conn):
        for r in rows:
            conn.execute("DELETE FROM suggestions WHERE canonical_key=? AND source LIKE 'rule:%'", (r["canonical_key"],))
            for s in rule_suggestions(r["caption"]):
                conn.execute("INSERT OR REPLACE INTO suggestions VALUES (?,?,?,?,?,?,?)",
                             (new_id("sug"), r["canonical_key"], f"rule:{s['rule']}", s["field"], s["value"], s["evidence"], iso(utcnow())))
                n += 1
    return n


def ai_classification_hook(*_args, **_kwargs):
    """Placeholder for a future, approved AI classifier. Disabled by default: real research data must not be
    sent to external AI models without IRB approval and data-use rights. Suggestions would be stored with
    source='ai:<model>' and never written to the coding table."""
    raise RuntimeError("AI classification is disabled. Enable only after documented approval (see STATUS.md).")


def validate_coding(values: dict) -> list[str]:
    errs = []
    for f, spec in CODEBOOK.items():
        v = values.get(f) or ""
        if v and v not in spec["values"]:
            errs.append(f"{f}: {v!r} not in codebook {CODEBOOK_VERSION}")
    if values.get("sponsorship_classification") == "confirmed_observable_evidence":
        if not (values.get("evidence") or "").strip():
            errs.append("confirmed_observable_evidence requires evidence text or reference")
        if values.get("explicit_ad_disclosure") != "yes" and values.get("paid_partnership_marker") != "yes" \
                and "explicit" not in (values.get("evidence") or "").lower():
            errs.append("confirmed sponsorship needs a disclosure, a paid-partnership marker, or an explicit statement "
                        "(write 'explicit statement: ...' in evidence); a tag/mention alone is not enough")
    if not values.get("primary_theme"):
        errs.append("primary_theme is required")
    return errs


def save_coding(conn: sqlite3.Connection, canonical_key: str, coder_id: str, values: dict,
                role: str = "independent", codebook_version: str = CODEBOOK_VERSION) -> str:
    coder_id = (coder_id or "").strip()
    if not coder_id:
        raise ValueError("coder_id required")
    errs = validate_coding(values)
    if errs:
        raise ValueError("; ".join(errs))
    now = iso(utcnow())
    row = conn.execute("SELECT coding_id FROM coding WHERE canonical_key=? AND coder_id=? AND role=? AND codebook_version=?",
                       (canonical_key, coder_id, role, codebook_version)).fetchone()
    cid = row["coding_id"] if row else new_id("cod")
    cols = CODING_FIELDS
    with transaction(conn):
        if row:
            conn.execute(f"UPDATE coding SET coded_at_utc=?, {', '.join(c + '=?' for c in cols)} WHERE coding_id=?",
                         [now] + [values.get(c) or None for c in cols] + [cid])
        else:
            conn.execute(f"INSERT INTO coding (coding_id, canonical_key, codebook_version, coder_id, role, coded_at_utc, {', '.join(cols)}) "
                         f"VALUES ({','.join('?' * (6 + len(cols)))})",
                         [cid, canonical_key, codebook_version, coder_id, role, now] + [values.get(c) or None for c in cols])
        conn.execute("INSERT INTO coding_audit (coding_id, changed_at_utc, snapshot_json) VALUES (?,?,?)",
                     (cid, now, json.dumps({"coder_id": coder_id, "role": role, **{c: values.get(c) for c in cols}})))
    return cid


def cohens_kappa(a: list, b: list) -> dict:
    """Cohen's kappa for two coders on paired nominal labels."""
    if len(a) != len(b):
        raise ValueError("label lists must be paired")
    n = len(a)
    if n == 0:
        return {"n": 0, "observed_agreement": None, "expected_agreement": None, "kappa": None,
                "note": "no mutually coded items"}
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb.get(k, 0) for k in ca) / (n * n)
    if pe == 1:
        kappa, note = None, "undefined: both coders used a single identical category (expected agreement = 1)"
    else:
        kappa, note = (po - pe) / (1 - pe), ""
    caveats = []
    if n < 30:
        caveats.append(f"small sample (n={n}); kappa is unstable")
    if len(set(a) | set(b)) > 1 and max((ca + cb).values()) / (2 * n) > 0.8:
        caveats.append("highly skewed category prevalence; kappa may be low despite high agreement (prevalence paradox)")
    return {"n": n, "observed_agreement": round(po, 4), "expected_agreement": round(pe, 4),
            "kappa": None if kappa is None else round(kappa, 4), "note": "; ".join([note] + caveats).strip("; ")}


def agreement_report(conn: sqlite3.Connection, coder_a: str, coder_b: str, codebook_version: str = CODEBOOK_VERSION) -> list[dict]:
    rows = conn.execute(
        """SELECT a.*, b.coding_id AS _b FROM coding a JOIN coding b ON a.canonical_key=b.canonical_key
           WHERE a.coder_id=? AND b.coder_id=? AND a.role='independent' AND b.role='independent'
             AND a.codebook_version=? AND b.codebook_version=?""", (coder_a, coder_b, codebook_version, codebook_version)).fetchall()
    keys = [r["canonical_key"] for r in rows]
    a_map = {r["canonical_key"]: dict(r) for r in rows}
    b_rows = {r["canonical_key"]: dict(r) for r in conn.execute(
        "SELECT * FROM coding WHERE coder_id=? AND role='independent' AND codebook_version=?", (coder_b, codebook_version))}
    out = []
    for f in NOMINAL_FIELDS:
        pairs = [(a_map[k].get(f), b_rows[k].get(f)) for k in keys
                 if a_map[k].get(f) not in (None, "") and b_rows[k].get(f) not in (None, "")]
        res = cohens_kappa([p[0] for p in pairs], [p[1] for p in pairs])
        out.append({"field": f, **res})
    return out
