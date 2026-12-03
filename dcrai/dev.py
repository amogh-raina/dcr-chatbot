"""Local launcher for demo 1.0.0; never creates tunnels or rotates credentials."""
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def _arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--service', choices=('all', 'app', 'retrieval'), default='all')
    parser.add_argument('--bundle', type=Path, default=ROOT / 'faq_search/bundles/current')
    parser.add_argument('--app-port', type=int, default=8080)
    parser.add_argument('--retrieval-port', type=int, default=8090)
    parser.add_argument('--check', action='store_true', help='validate configuration and bundle without starting services')
    args = parser.parse_args(argv)
    if not all(1 <= port <= 65535 for port in (args.app_port, args.retrieval_port)):
        parser.error('ports must be between 1 and 65535')
    if args.service == 'all' and args.app_port == args.retrieval_port:
        parser.error('app and retrieval ports must differ')
    return args


def _port_available(port):
    try:
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', port))
    except OSError:
        raise ValueError(f'Port {port} is in use; leave that process running or choose another port') from None


def _stop(children):
    for child in children:
        if child.poll() is None:
            child.terminate()
    for child in children:
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def main(argv=None):
    args = _arguments(argv)
    os.environ['KNOWLEDGE_BUNDLE_DIR'] = str(args.bundle.resolve())
    try:
        from dcrai.release_config import activate_release
        release = activate_release(validate_secrets=True, role='retrieval' if args.service == 'retrieval' else 'app')
        from faq_search.knowledge_release import validate
        validate(args.bundle)
        if args.service != 'retrieval':
            from dcrai.web.access import validate_credentials
            validate_credentials(os.environ.get('DEMO_USERNAME'), os.environ.get('DEMO_PASSWORD_HASH'))
        if args.check:
            print(f"Demo {release['release_version']}: configuration and knowledge bundle validated.")
            return 0
        ports = ([args.app_port, args.retrieval_port] if args.service == 'all' else
                 [args.app_port if args.service == 'app' else args.retrieval_port])
        for port in ports:
            _port_available(port)
    except (ValueError, OSError, KeyError) as error:
        # Our configuration validators report names only, never credential values.
        if isinstance(error, OSError):
            print('Select a valid knowledge bundle with --bundle; see the local setup guide.', file=sys.stderr)
        else:
            print(str(error), file=sys.stderr)
        return 2
    if args.service == 'retrieval':
        from faq_search.api import main as retrieval
        return retrieval(['--host', '127.0.0.1', '--port', str(args.retrieval_port)])
    if args.service == 'app':
        from app import create_app
        from waitress import serve
        serve(create_app(), host='127.0.0.1', port=args.app_port, threads=8)
        return 0
    children = []
    try:
        for service in ('retrieval', 'app'):
            children.append(subprocess.Popen([
                sys.executable, '-u', '-m', 'dcrai.dev', '--service', service, '--bundle', str(args.bundle.resolve()),
                '--app-port', str(args.app_port), '--retrieval-port', str(args.retrieval_port),
            ], cwd=ROOT, start_new_session=True))
        print(f'Demo: http://127.0.0.1:{args.app_port}/demo; retrieval: http://127.0.0.1:{args.retrieval_port}', flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(.25)
        print('A local service exited; stopping the other service.', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        _stop(children)


if __name__ == '__main__':
    raise SystemExit(main())
