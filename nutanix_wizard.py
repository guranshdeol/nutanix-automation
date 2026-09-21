"""Nutanix multi-cluster command runner - easy guided wizard.

OpenClaw-style terminal flow: one question at a time (arrow-key lists,
masked secrets, spinners) instead of a full dashboard. Steps:

  PC address -> login (local user or API key) -> pick clusters (PEs + PC)
  -> SSH creds (same or per-cluster) -> command -> rich PASS/FAIL results

Launch: ./run.sh / .\run.ps1  (venv + deps handled automatically)
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import questionary
from questionary import Choice
from rich.console import Console
from rich.panel import Panel
from rich.progress import (BarColumn, Progress, SpinnerColumn, TextColumn,
                           TimeElapsedColumn)
from rich.rule import Rule
from rich.table import Table

from nutanix_api import PrismCluster, PrismSession
from ssh_runner import CommandResult, run_remote_command

console = Console()


def abort(msg: str = "Cancelled. Bye!") -> None:
    console.print(f"\n[dim]{msg}[/dim]")
    raise SystemExit(0)


def banner() -> None:
    console.print(Panel.fit(
        "[bold cyan]Nutanix multi-cluster command runner[/bold cyan]\n"
        "[dim]Guided setup: connect > pick clusters > creds > run > results[/dim]",
        border_style="cyan"))


def need(text: str):
    """questionary validator: accept non-empty input, else show *text*."""
    def _check(value: str):
        return True if value and value.strip() else text
    return _check


def ask_pc_host() -> str:
    ans = questionary.text(
        "Prism Central IP or FQDN:",
        validate=need("Enter an IP or FQDN, e.g. 10.0.0.10"),
        qmark=">").ask()
    if not ans:
        abort()
    return ans.strip().replace("https://", "").replace("http://", "").rstrip("/")


def ask_auth() -> tuple[str, str, str]:
    """Returns (username, password, api_key) - only one method filled."""
    method = questionary.select(
        "How do you want to log in to Prism Central?",
        choices=["Local user + password", "API key"],
        qmark=">").ask()
    if not method:
        abort()
    if method == "API key":
        key = questionary.password(
            "API key (X-ntnx-api-key):",
            validate=need("Paste the API key"),
            qmark=">").ask()
        if not key:
            abort()
        return "", "", key.strip()
    user = questionary.text(
        "Local username:",
        validate=need("Enter the username"),
        qmark=">").ask()
    if not user:
        abort()
    pwd = questionary.password("Password:", qmark=">").ask()
    if pwd is None:
        abort()
    return user.strip(), pwd, ""


def ask_verify_ssl() -> bool:
    ans = questionary.confirm(
        "Skip TLS certificate check? (needed for self-signed certs)",
        default=True, qmark=">").ask()
    if ans is None:
        abort()
    return not ans


def connect(host: str, user: str, pwd: str, key: str,
            verify: bool) -> tuple:
    """Connect + list clusters. Returns (session|None, clusters, message)."""
    session = PrismSession(host, user, pwd, key, verify_ssl=verify)
    with console.status(f"[cyan]Connecting to {host} ...[/cyan]",
                        spinner="dots"):
        ok, msg = session.test_connection()
    if not ok:
        return None, [], msg
    console.print(f"[green]OK[/green] {msg}")
    with console.status(
            "[cyan]Listing clusters (Prism Elements + Prism Central) ...[/cyan]",
            spinner="dots"):
        clusters = session.list_clusters()
        for c in clusters:
            if not c.vip:
                session.refresh_vip(c)
    return session, clusters, msg


def cluster_title(c: PrismCluster) -> str:
    tag = "PC" if c.kind == "Prism Central" else "PE"
    avail = "available" if c.is_available else "UNAVAILABLE"
    return (f"[{tag}] {c.name}  {c.vip or 'no VIP'} | "
            f"{c.version or 'version?'} | {avail}")


def pick_clusters(clusters: list) -> list:
    choices = [Choice(title=cluster_title(c), value=c.ext_id, checked=True)
               for c in clusters]
    sel = questionary.checkbox(
        "Pick target clusters (SPACE toggles, ENTER confirms):",
        choices=choices,
        validate=lambda a: True if a else "Tick at least one cluster",
        qmark=">").ask()
    if sel is None:
        abort()
    return [c for c in clusters if c.ext_id in sel]


def ask_user_pw(who: str, default_user: str = "nutanix") -> tuple[str, str]:
    user = questionary.text(f"SSH user for {who}:",
                            default=default_user, qmark=">").ask()
    if user is None:
        abort()
    pwd = questionary.password(
        f"SSH password for {who} (blank = key-based login):",
        qmark=">").ask()
    if pwd is None:
        abort()
    return (user.strip() or default_user), pwd


def collect_creds(selected: list) -> dict:
    """Same-creds checkbox -> shared pair, else per-cluster pairs."""
    same = questionary.confirm(
        "Use the same SSH credentials for all selected clusters?",
        default=True, qmark=">").ask()
    if same is None:
        abort()
    if same:
        user, pwd = ask_user_pw("all clusters")
        return {c.ext_id: (user, pwd) for c in selected}
    creds: dict = {}
    for c in selected:
        creds[c.ext_id] = ask_user_pw(f"{c.name} ({c.vip or 'no VIP'})")
    return creds


def ask_command() -> str:
    cmd = questionary.text(
        "Shell command to run on every target:",
        validate=need("Type a command, e.g. uptime"),
        qmark="$").ask()
    if not cmd:
        abort()
    return cmd.strip()


def run_everywhere(targets: list, creds: dict,
                   command: str) -> list:
    """SSH *command* to every target VIP in parallel with live progress."""
    results: list = []
    with Progress(SpinnerColumn(),
                  TextColumn("[progress.description]{task.description}"),
                  BarColumn(),
                  TextColumn("{task.completed}/{task.total}"),
                  TimeElapsedColumn(),
                  console=console) as progress:
        task = progress.add_task("Running command ...", total=len(targets))
        with ThreadPoolExecutor(max_workers=min(16, len(targets))) as pool:
            futs = {}
            for c in targets:
                user, pwd = creds[c.ext_id]
                futs[pool.submit(run_remote_command, c.vip, user, pwd,
                                 command, 22, 15,
                                 f"{c.name} ({c.vip})")] = c
            for fut in as_completed(futs):
                c = futs[fut]
                try:
                    res = fut.result()
                except Exception as exc:  # noqa: BLE001 - per-target FAIL
                    res = CommandResult(f"{c.name} ({c.vip})", c.vip,
                                        False, -1, "", "", 0.0, str(exc))
                results.append(res)
                mark = "[green]PASS[/green]" if res.ok else "[red]FAIL[/red]"
                progress.log(f"{mark} {res.target} "
                             f"(exit={res.exit_code}, {res.duration_s:.1f}s)")
                progress.advance(task)
    return sorted(results, key=lambda r: (not r.ok, r.target))
"""Wizard part 3/3: results display, export, main guided loop."""


def show_results(results: list, command: str, verbose: bool = False) -> None:
    ok_n = sum(1 for r in results if r.ok)
    table = Table(title=f"Results: {command}", show_lines=True)
    table.add_column("Target")
    table.add_column("Status", justify="center")
    table.add_column("Exit", justify="right")
    table.add_column("Time", justify="right")
    table.add_column("Output (preview)")
    for r in results:
        status = "[green]PASS[/green]" if r.ok else "[red]FAIL[/red]"
        blob = (r.stderr.strip() or r.stdout.strip() or r.error)
        preview = "\n".join(blob.splitlines()[:5])[:300]
        table.add_row(r.target, status, str(r.exit_code),
                      f"{r.duration_s:.1f}s", preview)
    console.print(table)
    colour = "green" if ok_n == len(results) else "yellow"
    console.print(Panel(f"[green]{ok_n} PASS[/green] / "
                        f"[red]{len(results) - ok_n} FAIL[/red]",
                        title="Summary", border_style=colour))
    if not verbose:
        return
    for r in results:
        style = "green" if r.ok else "red"
        parts = []
        if r.stdout.strip():
            parts.append("[bold]stdout:[/bold]\n" + r.stdout.rstrip()[:4000])
        if r.stderr.strip():
            parts.append("[bold]stderr:[/bold]\n" + r.stderr.rstrip()[:4000])
        if not r.ok and r.error and not r.stderr.strip():
            parts.append(r.error)
        console.print(Panel("\n\n".join(parts) if parts else "(no output)",
                            title=f"{r.status}: {r.target} "
                                  f"(exit={r.exit_code})",
                            border_style=style))


def export_results(results: list, command: str) -> tuple[str, str]:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    txt = f"nutanix-cmd-{stamp}.txt"
    js = f"nutanix-cmd-{stamp}.json"
    ok_n = sum(1 for r in results if r.ok)
    with open(txt, "w", encoding="utf-8") as fh:
        fh.write(f"Nutanix multi-cluster run "
                 f"{datetime.now():%Y-%m-%d %H:%M:%S}\n")
        fh.write(f"Command: {command}\n")
        fh.write(f"Summary: {ok_n} PASS / {len(results) - ok_n} FAIL\n")
        fh.write("=" * 70 + "\n")
        for r in results:
            fh.write(f"\n[{r.status}] {r.target} "
                     f"(exit={r.exit_code}, {r.duration_s:.1f}s)\n")
            if r.error:
                fh.write(f"  error: {r.error}\n")
            if r.stdout.strip():
                fh.write(f"  --- stdout ---\n{r.stdout.rstrip()}\n")
            if r.stderr.strip():
                fh.write(f"  --- stderr ---\n{r.stderr.rstrip()}\n")
    with open(js, "w", encoding="utf-8") as fh:
        json.dump({"command": command,
                   "summary": {"pass": ok_n,
                               "fail": len(results) - ok_n},
                   "results": [r.__dict__ for r in results]}, fh, indent=2)
    return txt, js


def ask_verbose() -> bool:
    ans = questionary.confirm("Show full output per cluster?",
                              default=False, qmark=">").ask()
    return bool(ans)


def main() -> None:
    banner()
    host = ask_pc_host()
    session = None
    clusters: list = []
    while session is None:
        user, pwd, key = ask_auth()
        verify = ask_verify_ssl()
        session, clusters, msg = connect(host, user, pwd, key, verify)
        if session is None:
            console.print(Panel(f"[red]{msg}[/red]",
                                title="Connection failed",
                                border_style="red"))
            nxt = questionary.select(
                "What now?",
                choices=["Try again", "Change PC address", "Quit"],
                qmark=">").ask()
            if nxt == "Change PC address":
                host = ask_pc_host()
            elif nxt != "Try again":
                abort()
    if not clusters:
        console.print("[yellow]No clusters registered to "
                      "this Prism Central.[/yellow]")
        abort()
    pcs = sum(1 for c in clusters if c.kind == "Prism Central")
    console.print(f"[dim]Found {len(clusters)} cluster(s): "
                  f"{len(clusters) - pcs} Prism Element(s), "
                  f"{pcs} Prism Central.[/dim]")
    selected = pick_clusters(clusters)
    creds = collect_creds(selected)
    while True:
        command = ask_command()
        targets = [c for c in selected if c.vip]
        skipped = [c.name for c in selected if not c.vip]
        if skipped:
            console.print("[yellow]Skipping (no VIP known): "
                          + ", ".join(skipped) + "[/yellow]")
        if not targets:
            console.print("[red]Nothing to run on. "
                          "Pick clusters again.[/red]")
            selected = pick_clusters(clusters)
            creds = collect_creds(selected)
            continue
        console.print(Rule(f"Running on {len(targets)} cluster(s)"))
        results = run_everywhere(targets, creds, command)
        show_results(results, command, verbose=ask_verbose())
        if questionary.confirm("Save results to .txt + .json?",
                               default=True, qmark=">").ask():
            txt, js = export_results(results, command)
            console.print(f"[green]Saved {txt} + {js}[/green]")
        nxt = questionary.select(
            "What next?",
            choices=["Run another command",
                     "Change clusters / credentials",
                     "Quit"],
            qmark=">").ask()
        if nxt == "Run another command":
            continue
        if nxt == "Change clusters / credentials":
            selected = pick_clusters(clusters)
            creds = collect_creds(selected)
            continue
        abort("Done. Bye!")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        abort("Interrupted. Bye!")

