"""CLI for reviewing exported or synthetic contF observations."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .evolution import review
from .sam_features import TRACKS


def run_sam_patterns(args: argparse.Namespace) -> None:
    if args.sam_command == "build":
        from .sam_library import build

        baselines, _ = build(args.input, args.output)
        for track, record in baselines.items():
            print(f"{track}: {record['status']}; "
                  f"{record['eligible_accounts']} accounts, {record['hits']}/{record['eligible']} hits")
    elif args.sam_command == "replay":
        from .sam_replay import replay

        for filename, digest in replay(args.input, args.expected).items():
            print(f"Byte-identical {filename}: {digest}")
    else:
        from .sam_score import score_track

        library = json.loads(args.library.read_text(encoding="utf-8"))
        result = score_track(library, args.track, args.title, args.concept, args.duration)
        print(json.dumps(result, ensure_ascii=False, indent=2))


def load_rows(path: str) -> list[dict[str, Any]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list) or any(not isinstance(x, dict) for x in data):
        raise ValueError(f"{path}: expected an array of objects")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(prog="contf")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("review", help="Read-only experiment review")
    run.add_argument("--experiments", required=True)
    run.add_argument("--observations", required=True)
    run.add_argument("--target-hours", type=float, default=72.0)
    run.add_argument("--tolerance-hours", type=float, default=12.0)
    run.add_argument("--min-comparable", type=int, default=5)
    run.add_argument("--json", action="store_true", help="Machine-readable output")
    slice_cmd = sub.add_parser("slice", help="Offline shot queue, audit and storyboard preview")
    slice_cmd.add_argument("project", type=Path)
    slice_cmd.add_argument("--root", type=Path, default=Path("."))
    slice_cmd.add_argument("--out", type=Path, required=True)
    slice_cmd.add_argument("--receipt", type=Path, action="append", default=[])
    slice_cmd.add_argument("--approval", type=Path, action="append", default=[])
    slice_cmd.add_argument("--no-render", action="store_true")
    slice_cmd.add_argument("--width", type=int, default=640)
    slice_cmd.add_argument("--height", type=int, default=360)
    slice_cmd.add_argument("--fps", type=int, default=12)
    sam = sub.add_parser("sam-patterns", help="Offline Sam's Cash Desk peer pattern research")
    sam_sub = sam.add_subparsers(dest="sam_command", required=True)
    sam_build = sam_sub.add_parser("build", help="Build baselines and patterns from the v2 CSVs")
    sam_build.add_argument("--input", type=Path, required=True)
    sam_build.add_argument("--output", type=Path, required=True)
    sam_replay = sam_sub.add_parser("replay", help="Rebuild and compare both JSON outputs byte for byte")
    sam_replay.add_argument("--input", type=Path, required=True)
    sam_replay.add_argument("--expected", type=Path, required=True)
    sam_score = sam_sub.add_parser("score", help="Score public copy or a concept proxy for one track")
    sam_score.add_argument("--library", type=Path, required=True)
    sam_score.add_argument("--track", choices=TRACKS, required=True)
    sam_score.add_argument("--title", default="", help="YouTube title or TikTok published caption")
    sam_score.add_argument("--concept", default="", help="English draft concept")
    sam_score.add_argument("--duration", type=int, help="planned duration in whole seconds")
    args = parser.parse_args()
    if args.command == "sam-patterns":
        if args.sam_command == "score":
            if not args.title.strip() and not args.concept.strip() and args.duration is None:
                sam_score.error("provide --title, --concept or --duration")
            if args.duration is not None and args.duration <= 0:
                sam_score.error("--duration must be positive")
        try:
            run_sam_patterns(args)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            sam.error(str(exc))
        return 0
    if args.command == "slice":
        from .slice import run_slice
        try:
            result = run_slice(json.loads(args.project.read_text(encoding="utf-8")),
                               args.root, args.out, receipts=args.receipt, approvals=args.approval,
                               no_render=args.no_render, width=args.width,
                               height=args.height, fps=args.fps)
        except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
            print(json.dumps({"error": str(exc)}))
            return 2
        print(json.dumps(result, indent=2))
        return 2 if result["errors"] else 0
    if args.command == "review":
        result = review(
            load_rows(args.experiments), load_rows(args.observations),
            target_hours=args.target_hours,
            tolerance_hours=args.tolerance_hours,
            min_comparable_variants=args.min_comparable,
        )
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            for item in result["experiments"]:
                print(f"{item['experiment_id']}: {item['decision']} "
                      f"({item['comparable_count']} comparable; {item['primary_metric']})")
                for variant in item["variants"]:
                    val = variant["metrics"].get(item["primary_metric"])
                    print(f"  {variant['variant_id']}: {val if val is not None else 'missing'}")
                print(f"  NOTE: {item['caveat']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
