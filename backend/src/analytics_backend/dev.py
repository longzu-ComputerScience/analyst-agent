"""Run API and worker together: python -m analytics_backend.dev."""
import os
import signal
import subprocess
import sys
import threading
import time

from .config import ROOT, Settings


def _forward(name, stream):
    try:
        for line in stream:
            print(f'[{name}] {line.rstrip()}', flush=True)
    finally:
        stream.close()


def _stop(children):
    for _, child in children:
        if child.poll() is None:
            try:
                child.send_signal(signal.CTRL_BREAK_EVENT if os.name == 'nt' else signal.SIGINT)
            except OSError:
                pass
    for _, child in children:
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            if os.name == 'nt':
                # Venv launchers and any descendants must stop together on Windows.
                subprocess.run(['taskkill', '/PID', str(child.pid), '/T', '/F'],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    check=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                child.kill()
            child.wait()


def run_services(services):
    children, readers = [], []
    env = {**os.environ, 'PYTHONUNBUFFERED': '1', 'PYTHONIOENCODING': 'utf-8'}
    try:
        for name, command in services:
            child = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace',
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0,
                start_new_session=os.name != 'nt')
            children.append((name, child))
            reader = threading.Thread(target=_forward, args=(name, child.stdout), daemon=True)
            reader.start()
            readers.append(reader)
        print('[Backend] API + Worker started. Press Ctrl+C to stop both.', flush=True)
        while True:
            for name, child in children:
                code = child.poll()
                if code is not None:
                    print(f'[Backend] {name} exited (code {code}); stopping the other service.', flush=True)
                    return code or 1
            time.sleep(0.1)
    except KeyboardInterrupt:
        print('\n[Backend] Stopping API + Worker...', flush=True)
        return 0
    except OSError:
        print('[Backend] Could not start services. Check Python and installed dependencies.', flush=True)
        return 1
    finally:
        _stop(children)
        for reader in readers:
            reader.join(timeout=2)


def main():
    settings = Settings.read()
    try:
        for key in ('AGENT_API_KEY', 'AGENT_MODEL', 'AGENT_ENDPOINT'):
            settings.required(key)
        host, port = settings.get('API_HOST', '127.0.0.1'), int(settings.get('API_PORT', 8000))
        if not 1 <= port <= 65535:
            raise ValueError('API_PORT must be between 1 and 65535')
    except ValueError as exc:
        print(f'[Backend] {exc}', flush=True)
        return 1
    return run_services([
        ('API', [sys.executable, '-u', '-m', 'uvicorn', 'analytics_backend.main:app',
                 '--host', host, '--port', str(port), '--no-access-log']),
        ('Worker', [sys.executable, '-u', '-m', 'analytics_backend.worker']),
    ])


if __name__ == '__main__':
    raise SystemExit(main())
