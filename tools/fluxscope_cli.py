"""Project API v1 command line. Credentials are read from a file, never echoed."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from sdk import Client, APIError


def main(argv=None):
    p = argparse.ArgumentParser(description='FluxScope 项目与服务批次')
    p.add_argument('--origin', default='http://127.0.0.1:8879')
    p.add_argument('--credential-file', type=Path)
    commands = p.add_subparsers(dest='command', required=True)
    commands.add_parser('list')
    create = commands.add_parser('create'); create.add_argument('name')
    show = commands.add_parser('show'); show.add_argument('project')
    submit = commands.add_parser('submit'); submit.add_argument('project'); submit.add_argument('request_file', type=Path); submit.add_argument('--submission-id')
    wait = commands.add_parser('wait'); wait.add_argument('project'); wait.add_argument('batch'); wait.add_argument('--timeout', type=float, default=3600)
    control = commands.add_parser('control'); control.add_argument('project'); control.add_argument('batch'); control.add_argument('action', choices=['pause', 'resume', 'cancel', 'recover'])
    events = commands.add_parser('events'); events.add_argument('project'); events.add_argument('run'); events.add_argument('--offset', type=int, default=0)
    record = commands.add_parser('record'); record.add_argument('project'); record.add_argument('run'); record.add_argument('output', type=Path)
    download = commands.add_parser('capsule'); download.add_argument('project'); download.add_argument('output', type=Path)
    args = p.parse_args(argv)
    try:
        key = args.credential_file.read_text(encoding='ascii').strip() if args.credential_file else None
        client = Client(args.origin, key)
        if args.command == 'list':
            value = client.projects()
        elif args.command == 'create':
            value = client.create(args.name)
        elif args.command == 'show':
            value = client.project(args.project)
        elif args.command == 'submit':
            request = json.loads(args.request_file.read_text(encoding='utf-8-sig'))
            value = client.submit(args.project, request['items'], name=request.get('name', '批量实验'), submission_id=args.submission_id,
                                  not_before=request.get('not_before', 0), after_batch=request.get('after_batch'), failure_policy=request.get('failure_policy', 'stop'))
        elif args.command == 'wait':
            value = client.wait(args.project, args.batch, args.timeout)
        elif args.command == 'control':
            value = client.control(args.project, args.batch, args.action)
        elif args.command == 'events':
            value = client.events(args.project, args.run, args.offset)
        else:
            raw = client.capsule(args.project) if args.command == 'capsule' else json.dumps(client.record(args.project, args.run), ensure_ascii=False, allow_nan=False).encode()
            # Explicit output path, exclusive create: never overwrite an existing result.
            with args.output.open('xb') as stream:
                stream.write(raw)
            value = {'saved': str(args.output), 'bytes': len(raw)}
        print(json.dumps(value, ensure_ascii=False, allow_nan=False))
        return 5 if isinstance(value, dict) and value.get('state') in ('failed', 'cancelled', 'interrupted') else 0
    except APIError as error:
        print(json.dumps({'error': str(error), 'status': error.status, 'task': error.task}, ensure_ascii=False), file=sys.stderr)
        return 3 if error.status in (401, 403) else 4 if error.status == 0 else 2
    except (ValueError, OSError, KeyError) as error:
        print(json.dumps({'error': type(error).__name__}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
