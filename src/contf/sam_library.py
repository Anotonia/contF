from collections import defaultdict
import csv
from dataclasses import dataclass
import hashlib
import json
from statistics import median

from .sam_features import PATTERNS, TRACKS, extract, tag_fingerprint


MIN_CREATOR_VIDEOS = 10
HIT_MULTIPLE = 3
PATTERN_LIBRARY_SCHEMA_VERSION = 2
SUPPORT = {
    "tagged_hits": 10,
    "tagged_non_hits": 10,
    "matched_accounts": 5,
    "tagged_hit_accounts": 3,
    "tagged_non_hit_accounts": 3,
}
DIMENSIONS = ("accounting_cash_flow", "corporate_cases", "workshop_owners", "open_books")


@dataclass(frozen=True)
class Video:
    id: str
    creator: str
    account: str
    dimension: str
    url: str
    text: str
    duration: int | None
    views: int | None
    step: int | None


@dataclass(frozen=True)
class Observation:
    video: Video
    hit: bool
    robust: bool
    borderline: bool
    multiple: float
    features: dict


def optional_nat(value):
    if value == "":
        return None
    result = int(value)
    if result < 0:
        raise ValueError(f"negative numeric field: {value!r}")
    return result


def ingest(path, track):
    rows = []
    ids = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if (row["track"] != track or row["platform"] != ("youtube" if track.startswith("youtube_") else track)
                    or not row["id"] or not row["channel_id"] or not row["account"] or row["id"] in ids
                    or row["dimension"] not in DIMENSIONS):
                raise ValueError(f"invalid row identity in {track}: {row['id']!r}")
            ids.add(row["id"])
            views = optional_nat(row["views"])
            step = optional_nat(row["views_precision"])
            if (views is None) != (step is None):
                raise ValueError(f"incomplete view precision: {row['id']}")
            rows.append(Video(row["id"], row["channel_id"], row["account"], row["dimension"],
                              row["url"], row["title"].strip(), optional_nat(row["duration"]) or None, views, step))
    return rows


def assess(track, videos):
    observed, accounts = [], {}
    creators = defaultdict(list)
    for video in videos:
        creators[video.creator].append(video)
    for creator, rows in sorted(creators.items()):
        if len({(row.account, row.dimension) for row in rows}) != 1:
            raise ValueError(f"inconsistent creator identity: {rows[0].account}")
        measured = [r for r in rows if r.views is not None]
        values = [r.views for r in measured]
        midpoint = median(values) if values else None
        usable = len(values) >= MIN_CREATOR_VIDEOS and bool(midpoint)
        graded = []
        if usable:
            low = median(max(0, r.views - r.step) for r in measured)
            high = median(r.views + r.step for r in measured)
            for r in measured:
                hit = r.views >= HIT_MULTIPLE * midpoint
                robust = max(0, r.views - r.step) >= HIT_MULTIPLE * high
                non_hit = r.views + r.step < HIT_MULTIPLE * low
                graded.append(Observation(r, hit, robust, not (robust or non_hit),
                                          r.views / midpoint, extract(track, r.text, r.duration)))
            observed.extend(graded)
        accounts[creator] = {"account": rows[0].account, "dimension": rows[0].dimension,
                             "median_views": midpoint, "listed": len(rows), "with_views": len(measured),
                             **rates(graded)}
    return observed, accounts


def ratio(n, d):
    return round(n / d, 8) if d else None


def rates(graded):
    eligible = len(graded)
    hits = sum(r.hit for r in graded)
    robust = sum(r.robust for r in graded)
    return {"eligible": eligible, "eligible_accounts": len({r.video.creator for r in graded}),
            "hits": hits, "robust_hits": robust, "borderline": sum(r.borderline for r in graded),
            "hit_rate": ratio(hits, eligible), "robust_hit_rate": ratio(robust, eligible)}


def baseline(rows, observed, accounts):
    def counts(videos, obs):
        return {"listed": len(videos), "listed_accounts": len({v.creator for v in videos}),
                "with_views": sum(v.views is not None for v in videos), **rates(obs)}
    return {
        "status": "descriptive_baseline" if observed else "not_estimable",
        **counts(rows, observed),
        "dimensions": {key: counts([v for v in rows if v.dimension == key],
                                   [r for r in observed if r.video.dimension == key]) for key in DIMENSIONS},
        "creators": accounts,
    }


def compare(graded, pattern_id):
    """Compare the tagged share of hits with its expected share at each creator's control prevalence."""
    by_creator = defaultdict(lambda: [0, 0, 0, 0])
    unknown = 0
    for r in graded:
        value = r.features[pattern_id]
        if value is None:
            unknown += 1
        else:
            by_creator[r.video.creator][(0 if r.hit else 2) + (0 if value else 1)] += 1
    available = tuple(sum(v[i] for v in by_creator.values()) for i in range(4))
    matched = [v for _, v in sorted(by_creator.items()) if (v[0] + v[1]) and (v[2] + v[3])
               and (v[0] + v[2]) and (v[1] + v[3])]
    th, uh, tn, un = (sum(v[i] for v in matched) for i in range(4))
    expected = [(h + uh_) * n / (n + un_) for h, uh_, n, un_ in matched]
    total = sum(expected)
    used = {
        "tagged_hits": th, "tagged_non_hits": tn, "matched_accounts": len(matched),
        "tagged_hit_accounts": sum(v[0] > 0 for v in matched),
        "tagged_non_hit_accounts": sum(v[2] > 0 for v in matched),
    }
    missing = [k for k, threshold in SUPPORT.items() if used[k] < threshold]
    if not total:
        missing.append("no_tagged_control_expectation")
    leave_one = [ratio(th - row[0], total - account_expected)
                 for row, account_expected in zip(matched, expected)]
    defined = [estimate for estimate in leave_one if estimate is not None]
    return {
        "status": "untested" if missing else "supported",
        **used,
        "untagged_hits": uh,
        "untagged_non_hits": un,
        "available": dict(zip(("tagged_hits", "untagged_hits", "tagged_non_hits", "untagged_non_hits"), available),
                          unknown=unknown, tagged_accounts=sum(v[0] + v[2] > 0 for v in by_creator.values())),
        "hit_tag_share": ratio(th, th + uh),
        "creator_expected_control_tag_share": ratio(total, th + uh),
        "lift": ratio(th, total),
        "leave_one_creator_out": {"min": min(defined, default=None), "max": max(defined, default=None),
                                  "defined": len(defined), "attempted": len(matched)},
        "below_threshold": missing,
    }


def evidence_direction(nominal, robust):
    if nominal["status"] != "supported" or robust["status"] != "supported":
        return "insufficient"
    full = [nominal, robust]
    if any(t["leave_one_creator_out"]["defined"] != t["matched_accounts"] for t in full):
        return "unstable"
    if all(t["lift"] > 1 and t["leave_one_creator_out"]["min"] > 1 for t in full):
        return "positive"
    if all(t["lift"] < 1 and t["leave_one_creator_out"]["max"] < 1 for t in full):
        return "negative"
    return "unstable"


def examples(observed, pattern_id):
    selected = {}
    for r in sorted(observed, key=lambda v: (-v.multiple, v.video.id)):
        if r.robust and r.features[pattern_id] and r.video.creator not in selected:
            v = r.video
            selected[v.creator] = {"account": v.account, "id": v.id, "url": v.url,
                                   "text": v.text, "views": v.views, "multiple": round(r.multiple, 4)}
            if len(selected) == 3:
                break
    return list(selected.values())


def pattern_library(observed):
    stable_rows = [r for r in observed if not r.borderline]
    result = {}
    for pattern in PATTERNS:
        nominal = compare(observed, pattern.id)
        robust = compare(stable_rows, pattern.id)
        result[pattern.id] = {
            "label": pattern.label, "family": pattern.family, "source": pattern.source,
            "status": nominal["status"] if observed else "not_estimable",
            "score_direction": evidence_direction(nominal, robust),
            "nominal": nominal, "robust": robust,
            "robust_examples": examples(observed, pattern.id),
        }
    return result


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8", newline="\n")


def build(source, out):
    base, tracks, hashes = {}, {}, {}
    for track in TRACKS:
        path = source / f"{track}.csv"
        hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        videos = ingest(path, track)
        observed, accounts = assess(track, videos)
        base[track] = baseline(videos, observed, accounts)
        tracks[track] = pattern_library(observed)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "baselines.json", {
        "schema_version": 1, "input_sha256": hashes, "minimum_creator_views_rows": MIN_CREATOR_VIDEOS,
        "breakout_multiple": HIT_MULTIPLE, "tracks": base,
    })
    write_json(out / "patterns.json", {
        "schema_version": PATTERN_LIBRARY_SCHEMA_VERSION, "tag_fingerprint": tag_fingerprint(),
        "input_sha256": hashes, "support_threshold": SUPPORT, "tracks": tracks,
    })
    return base, tracks
