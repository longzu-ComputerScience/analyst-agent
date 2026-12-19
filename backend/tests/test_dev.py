import os
import subprocess
import sys
from contextlib import nullcontext
from unittest.mock import patch
import pytest

from analytics_backend import dev


def tracked_processes():
    children = []
    original = subprocess.Popen
    def spawn(*args, **kwargs):
        child = original(*args, **kwargs)
        # subprocess.run(taskkill) also uses Popen; track only service launches.
        if kwargs.get('cwd') == dev.ROOT:
            children.append(child)
        return child
    return children, spawn


def test_child_failure_stops_sibling_and_labels_logs(capsys):
    children, spawn = tracked_processes()
    services = [
        ('API', [sys.executable, '-u', '-c', "import time; print('api ready'); time.sleep(60)"]),
        ('Worker', [sys.executable, '-u', '-c', "import time; time.sleep(.4); print('worker failed'); raise SystemExit(7)"]),
    ]
    with patch.object(dev.subprocess, 'Popen', side_effect=spawn):
        result = dev.run_services(services)
    assert result == 7
    assert len(children) == 2 and all(child.poll() is not None for child in children)
    output = capsys.readouterr().out
    assert '[API] api ready' in output
    assert '[Worker] worker failed' in output


@pytest.mark.parametrize('force_shutdown', [False, True])
def test_ctrl_c_stops_both_children(force_shutdown):
    if force_shutdown and os.name != 'nt':
        pytest.skip('Windows taskkill fallback')
    children, spawn = tracked_processes()
    command = [sys.executable, '-u', '-c', 'import time; time.sleep(60)']
    # Ignore the graceful signal to exercise taskkill with real child processes.
    signal_patch = patch.object(subprocess.Popen, 'send_signal') if force_shutdown else nullcontext()
    with signal_patch, patch.object(dev.subprocess, 'Popen', side_effect=spawn), \
         patch.object(dev, 'time') as fake_clock:
        # Mock only this module's clock; patching stdlib time.sleep also affects Popen.wait.
        fake_clock.sleep.side_effect = KeyboardInterrupt
        assert dev.run_services([('API', command), ('Worker', command)]) == 0
    assert len(children) == 2 and all(child.poll() is not None for child in children)


def test_start_failure_cleans_already_started_child(capsys):
    children, original_spawn = tracked_processes()
    def spawn(*args, **kwargs):
        if children:
            raise OSError('private error detail must not appear')
        return original_spawn(*args, **kwargs)
    command = [sys.executable, '-u', '-c', 'import time; time.sleep(60)']
    with patch.object(dev.subprocess, 'Popen', side_effect=spawn):
        assert dev.run_services([('API', command), ('Worker', command)]) == 1
    assert all(child.poll() is not None for child in children)
    assert 'private error detail' not in capsys.readouterr().out


@pytest.mark.skipif(os.name != 'nt', reason='Windows venv launcher process tree')
def test_forced_shutdown_stops_actual_venv_interpreter(tmp_path):
    import ctypes
    from ctypes import wintypes
    pid_file = tmp_path / 'owned-interpreter.pid'
    descendant = ("import os,signal,time; from pathlib import Path; "
              "signal.signal(signal.SIGBREAK,signal.SIG_IGN); "
              f"Path({str(pid_file)!r}).write_text(str(os.getpid())); time.sleep(60)")
    script = ("import signal,subprocess,sys,time; signal.signal(signal.SIGBREAK,signal.SIG_IGN); "
              f"subprocess.Popen([sys.executable,'-c',{descendant!r}]); time.sleep(60)")
    children, spawn = tracked_processes()
    services = [('API', [sys.executable, '-u', '-c', script]),
                ('Worker', [sys.executable, '-c', 'import time; time.sleep(1); raise SystemExit(7)'])]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    try:
        with patch.object(dev.subprocess, 'Popen', side_effect=spawn):
            assert dev.run_services(services) == 7
        assert pid_file.exists(), 'Fake interpreter must start before shutdown'
        actual_pid = int(pid_file.read_text())
        handle = kernel.OpenProcess(0x00100000, False, actual_pid)
        if handle:
            try:
                assert kernel.WaitForSingleObject(handle, 0) == 0, 'Actual interpreter is still alive'
            finally:
                kernel.CloseHandle(handle)
        else:
            assert ctypes.get_last_error() == 87  # Process already exited.
    finally:
        if pid_file.exists():
            subprocess.run(['taskkill', '/PID', pid_file.read_text().strip(), '/T', '/F'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
