import json
import math
import os
import subprocess

import psutil

from .common import IngestionError


def choose_workers(conn, requested='auto'):
    host_cpu = os.cpu_count() or 1
    available_gib = psutil.virtual_memory().available / 1024**3
    docker_cpu, docker_ram = None, None
    try:
        info = subprocess.run(['docker', 'info', '--format', '{{json .}}'],
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=8, check=True)
        data = json.loads(info.stdout)
        docker_cpu, docker_ram = int(data['NCPU']), int(data['MemTotal']) / 1024**3
        if docker_cpu < 1 or docker_ram <= 0:
            raise ValueError('Docker limits unavailable')
        # Respect per-container quotas when Compose applies limits too.
        inspected = subprocess.run(['docker', 'compose', 'ps', '-q', 'postgres'],
                                   capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=8, check=True)
        container = inspected.stdout.strip()
        if container:
            raw = subprocess.run(['docker', 'inspect', container, '--format', '{{json .HostConfig}}'],
                                 capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=8, check=True)
            limits = json.loads(raw.stdout)
            if limits.get('NanoCpus', 0) > 0:
                docker_cpu = min(docker_cpu, max(1, math.floor(limits['NanoCpus'] / 1e9)))
            elif limits.get('CpuQuota', 0) > 0 and limits.get('CpuPeriod', 0) > 0:
                docker_cpu = min(docker_cpu, max(1, limits['CpuQuota'] // limits['CpuPeriod']))
            if limits.get('CpusetCpus'):
                count = 0
                for segment in limits['CpusetCpus'].split(','):
                    bounds = [int(x) for x in segment.split('-')]
                    count += bounds[-1] - bounds[0] + 1
                docker_cpu = min(docker_cpu, count)
            if limits.get('Memory', 0) > 0:
                docker_ram = min(docker_ram, limits['Memory'] / 1024**3)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        docker_cpu, docker_ram = None, None
    max_connections = int(conn.execute('SHOW max_connections').fetchone()[0])
    used = conn.execute('SELECT count(*) FROM pg_stat_activity').fetchone()[0]
    # Reserve ten connections and three GiB across OS/DB/other applications.
    connection_cap = max_connections - used - 10
    if connection_cap < 1:
        raise IngestionError('Not enough free database connections')
    if docker_cpu is None:
        cap = 1
    else:
        cpu_cap = max(1, min(host_cpu, docker_cpu) // 2)
        memory_cap = max(1, math.floor(min(available_gib, docker_ram) - 3))
        cap = min(4, cpu_cap, memory_cap, connection_cap)
    if requested == 'auto':
        workers = cap
    else:
        try:
            workers = int(requested)
        except ValueError:
            raise IngestionError('--workers must be auto or a positive integer') from None
        if workers < 1 or workers > cap:
            raise IngestionError(f'Requested workers exceed the current conservative limit ({cap})')
    return {'workers': workers, 'host_cpu': host_cpu, 'docker_cpu': docker_cpu,
            'host_available_gib': round(available_gib, 2),
            'docker_memory_gib': round(docker_ram, 2) if docker_ram else None,
            'connection_budget': connection_cap,
            'note': 'Conservative cap, not a performance benchmark; unknown Docker limits -> one worker'}
