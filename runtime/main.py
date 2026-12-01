"""FluxScope: the single application entry point (Python 3.8+)."""
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description='FluxScope · local inference observatory')
    parser.add_argument('command', nargs='?', default='serve',
                        choices=['serve', 'bundle', 'package', 'check', 'validate'])
    parser.add_argument('--port', type=int, default=8879)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--source-root', default=str(ROOT.parents[1]))
    parser.add_argument('--python', help='Interpreter for isolated validation; defaults to the current Python')
    parser.add_argument('--test-timeout', type=float, default=60, help='Maximum seconds per isolated validation case')
    args = parser.parse_args()
    if args.command == 'serve':
        from app.server import serve
        serve(args.port, not args.no_browser)
    elif args.command == 'bundle':
        from app.bundler import bundle
        bundle(Path(args.source_root))
    elif args.command == 'package':
        from app.bundler import package
        print(package())
    elif args.command == 'validate':
        import json
        from app.validation import validate
        report=validate(args.python,args.test_timeout)
        print(json.dumps({'status':report['status'],'passed':report['passed'],'skipped':report['skipped'],'report':report['output']},ensure_ascii=True))
        raise SystemExit(0 if report['status'] in ['PASS','PASS_WITH_SKIPS'] else 1)
    else:
        from app.bundler import check
        check()


if __name__ == '__main__':
    main()
