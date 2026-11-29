from collections import defaultdict
from math import isfinite, log2
import re

from .sam_features import PATTERNS, TRACKS, extract, tag_fingerprint
from .sam_library import PATTERN_LIBRARY_SCHEMA_VERSION


def conservative_lift(record):
    n, r = record["nominal"], record["robust"]
    if record["score_direction"] == "positive":
        return min(n["lift"], r["lift"], n["leave_one_creator_out"]["min"], r["leave_one_creator_out"]["min"])
    if record["score_direction"] == "negative":
        return max(n["lift"], r["lift"], n["leave_one_creator_out"]["max"], r["leave_one_creator_out"]["max"])
    return None


def evidence_view(key, record):
    return {
        "id": key, "label": record["label"], "family": record["family"], "status": record["status"],
        "score_direction": record["score_direction"], "nominal_lift": record["nominal"]["lift"],
        "robust_lift": record["robust"]["lift"], "matched_accounts": record["nominal"]["matched_accounts"],
        "leave_one_creator_out": record["nominal"]["leave_one_creator_out"],
        "robust_leave_one_creator_out": record["robust"]["leave_one_creator_out"],
        "below_threshold": record["nominal"]["below_threshold"],
        "robust_below_threshold": record["robust"]["below_threshold"],
    }


def score_track(library, track, title="", concept="", duration=None):
    if not isinstance(library, dict) or library.get("tag_fingerprint") != tag_fingerprint():
        raise ValueError("missing or mismatched tag fingerprint; rebuild patterns.json with sam-patterns build")
    if (track not in TRACKS or library.get("schema_version") != PATTERN_LIBRARY_SCHEMA_VERSION or
            set(library["tracks"].get(track, {})) != {p.id for p in PATTERNS}):
        raise ValueError("incompatible library schema or track")
    if duration is not None and (not isfinite(duration) or duration <= 0 or duration != int(duration)):
        raise ValueError("duration must be a positive whole number of seconds")
    records = library["tracks"][track]
    title, concept = title.strip(), concept.strip()
    is_concept_only = bool(concept and not title)
    features = extract(track, title or concept, duration)
    by_family = defaultdict(list)
    matched = []
    for p in PATTERNS:
        if not features[p.id]:
            continue
        record = records[p.id]
        signal = conservative_lift(record)
        matched.append({**evidence_view(p.id, record), "conservative_lift": signal})
        if signal is not None:
            by_family[p.family].append((p, record, signal))
    selected, conflicting = [], []
    for family, matches in sorted(by_family.items()):
        if len({record["score_direction"] for _, record, _ in matches}) > 1:
            conflicting.append(family)
            continue
        p, _, signal = min(matches, key=lambda match: (
            -len(match[0].terms), -match[1]["nominal"]["matched_accounts"], match[0].id))
        selected.append({"id": p.id, "family": family, "conservative_lift": signal})
    mean = (sum(log2(min(4.0, max(0.25, m["conservative_lift"]))) for m in selected) / len(selected)
            if selected else None)
    reasons = []
    text = title or concept
    if text and not re.search(r"[A-Za-z]{2}", text):
        reasons.append("text_rules_are_english")
    if is_concept_only:
        reasons.append("concept_as_hypothetical_public_text_not_validated_on_internal_briefs")
    if records[next(iter(records))]["status"] == "not_estimable":
        reasons.append("this_track_has_no_peer_denominator")
    elif not selected:
        reasons.append("no_applicable_directionally_stable_pattern")
    concept_tags = []
    if title and concept:
        tags = extract(track, concept, None)
        concept_tags = [p.id for p in PATTERNS if tags[p.id]]
    return {
        "track": track,
        "mode": "concept_proxy" if is_concept_only else "public_text" if title else "duration_only",
        "evidence_score": round(50 + 25 * mean, 1) if mean is not None else None,
        "score_meaning": "within-track evidence index; not a probability, quality grade, or cross-track comparison",
        "reasons": reasons,
        "scored_patterns": selected,
        "conflicting_families": conflicting,
        "matched_patterns": matched,
        "concept_tags_not_scored": concept_tags,
    }
