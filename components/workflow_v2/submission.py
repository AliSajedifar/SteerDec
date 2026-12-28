"""Choose a pre-Maker input by flag presence, before any delegation."""
import argparse
import json
from hashlib import sha256
import os
from pathlib import Path


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"{option_string} can be supplied only once")
        setattr(namespace, self.dest, values)


def add_inputs(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--intent-file", action=Once, type=Path)
    group.add_argument("--spec-file", action=Once, type=Path)


def parse_form(parser, args, mode):
    if mode == "preview" and args.spec_file is None:
        parser.error("preview requires --spec-file")
    if mode not in ("preview", "execute") and (args.intent_file or args.spec_file):
        parser.error(f"{mode} does not accept an intent or specification")
    if args.intent_file is not None:
        return dict(intent=args.intent_file.read_text(encoding="utf-8-sig"))
    if args.spec_file is None:
        return {}

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                parser.error("Duplicate specification key: " + key)
            result[key] = value
        return result

    try:
        value = json.loads(args.spec_file.read_bytes(), object_pairs_hook=unique,
                           parse_constant=lambda value: parser.error("Invalid JSON number: " + value))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if not isinstance(value, dict):
        parser.error("--spec-file requires a JSON object")
    return dict(specification=value)


def identity(request):
    data = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def preflight(argv, mode, root):
    """Use exactly the child's flag and value rules before starting a producer."""
    parser = argparse.ArgumentParser(prog="steerdec pre-maker", add_help=False, allow_abbrev=False)
    add_inputs(parser)
    args, _ = parser.parse_known_args(argv)
    # Producer arguments are interpreted relative to the dispatch working directory.
    if args.intent_file is not None:
        args.intent_file = root / args.intent_file
    if args.spec_file is not None:
        args.spec_file = root / args.spec_file
    return identity(parse_form(parser, args, mode))


def submission(parser, args, mode="execute"):
    request = parse_form(parser, args, mode)
    expected = os.environ.get("STEERDEC_PRE_MAKER_SUBMISSION_SHA256")
    if expected is not None and expected != identity(request):
        parser.error("Pre-Maker submission changed after argument validation")
    return request
