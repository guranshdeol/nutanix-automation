"""SSH command execution against Nutanix CVMs / hosts via Paramiko.

Nutanix v4 REST has no generic 'run shell command' API, so remote commands
go over SSH to each cluster's external virtual IP (PE VIP / PC VIP).
"""
from __future__ import annotations

import socket
import time
from dataclasses import dataclass

import paramiko


@dataclass
class CommandResult:
    target: str      # display name e.g. "PE-01 (10.0.0.11)"
    host: str        # IP actually dialled
    ok: bool
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    error: str = ""

    @property
    def status(self) -> str:
        return "PASS" if self.ok else "FAIL"


def run_remote_command(host: str, username: str, password: str, command: str,
                       port: int = 22, timeout: int = 15,
                       display: str = "") -> CommandResult:
    started = time.monotonic()
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(hostname=host, port=port, username=username, password=password,
                       timeout=timeout, banner_timeout=timeout,
                       auth_timeout=timeout, look_for_keys=False,
                       allow_agent=False)
    except (paramiko.AuthenticationException) as exc:
        return CommandResult(display or host, host, False, -1, "", "",
                             time.monotonic() - started, f"SSH auth failed for '{username}': {exc}")
    except (paramiko.SSHException, socket.error, OSError) as exc:
        return CommandResult(display or host, host, False, -1, "", "",
                             time.monotonic() - started, f"SSH connect to {host}: {exc}")
    try:
        _stdin, stdout, stderr = client.exec_command(command, timeout=timeout + 60)
        exit_code = stdout.channel.recv_exit_status()
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        ok = exit_code == 0
        return CommandResult(display or host, host, ok, exit_code, out, err,
                             time.monotonic() - started,
                             "" if ok else f"exit code {exit_code}")
    except Exception as exc:  # noqa: BLE001 - surface to TUI
        return CommandResult(display or host, host, False, -1, "", "",
                             time.monotonic() - started, f"exec failed: {exc}")
    finally:
        try:
            client.close()
        except Exception:  # noqa: BLE001 - best effort
            pass
