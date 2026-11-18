"""Convert private observation intervals to the existing KPI contract, offline."""
import argparse
import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from app.writing_observation import ObservationBatch, prepare

MAX_BYTES = 2*1024*1024


def convert(source: Path, target: Path):
    with source.open('rb') as stream:
        raw = stream.read(MAX_BYTES+1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Input is too large.')
    result = prepare(ObservationBatch.model_validate_json(raw.decode('utf-8-sig')))
    result['source_sha256'] = hashlib.sha256(raw).hexdigest()
    resolved = target.resolve()
    if any((parent/'.git').exists() for parent in (resolved.parent, *resolved.parents)):
        raise ValueError('Keep private observations outside Git checkouts.')
    text = json.dumps(result, ensure_ascii=False, indent=2)
    # Validate everything before creating a new output; never replace old evidence.
    with resolved.open('x', encoding='utf-8') as stream:
        stream.write(text)
    return {'status':'prepared', 'observations':result['observation_count'],
            'participants':result['participant_count'], 'safety_assessed':False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args=parser.parse_args(argv)
    try:
        result=convert(args.input, args.output)
    except (OSError, ValueError, ValidationError):
        print(json.dumps({'status':'failed', 'private_details_redacted':True}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
