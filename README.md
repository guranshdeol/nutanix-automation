<div align="center">

# 🟥 Nutanix Multi-Cluster Command Runner

### Run one shell command on every Nutanix cluster — from a guided terminal wizard

[![Python](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![Nutanix Prism v4](https://img.shields.io/badge/Nutanix-Prism%20v4-red)](https://developers.nutanix.com/)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey)](#-quickstart)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

*Connect to Prism Central → pick your Prism Elements → run `ncli` / `ncc` / any shell command everywhere in parallel → get a beautiful PASS/FAIL report.*

[✨ Features](#-features) •
[🚀 Quickstart](#-quickstart) •
[🏗️ Architecture](#️-architecture) •
[🔄 Process Flow](#-process-flow) •
[📖 Usage](#-usage) •
[🤝 Contributing](#-contributing)

</div>

---

## ✨ Features

| | What you get |
|---|---|
| 🧙 **Guided wizard** | One question at a time — arrow-key menus, masked secrets, spinners. No flags to memorise, no dashboard to learn. |
| 🔐 **PC auth, your way** | Local user + password **or** API key (`X-ntnx-api-key`, per the v4 `apiKeyAuthScheme`). TLS-skip toggle for self-signed certs. |
| 🖥️ **All clusters, one list** | Prism Elements **and** the Prism Central cluster via `listClusters`, with type (`AOS` vs `PRISM_CENTRAL`), version and VIP. |
| ☑️ **Targeted execution** | Tick exactly the clusters you want (`SPACE` toggles, `ENTER` confirms). |
| 👥 **Flexible SSH creds** | Same credentials everywhere **or** per-cluster overrides. |
| ⚡ **Parallel runs** | Commands fan out over SSH to every cluster VIP at once (up to 16 workers) with a live progress bar. |
| 📊 **Beautiful results** | Colour PASS/FAIL table + summary panel, optional full per-cluster output, one-click `.txt` + `.json` export. |
| 🔁 **Operator loop** | Run another command, change targets/creds, or quit — failed logins loop back to retry instead of crashing. |
| 🖥️ **Cross-platform** | `run.sh` (Linux/macOS) + `run.ps1` (Windows), self-bootstrapping `.venv` included. |

> 💡 **Why SSH and not the API?** Nutanix v4 REST has no generic *"run shell
> command"* endpoint, so remote execution goes over SSH (Paramiko) to each
> cluster's external VIP — typically `nutanix@<PE-VIP>` on the CVM.

---


## 🚀 Quickstart

**Prerequisites:** Python 3.10+ · network reachability to Prism Central (`:9440`) and to each cluster VIP (`:22`).

<table>
<tr><td><b>🐧 Linux / 🍎 macOS</b></td><td><b>🪟 Windows (PowerShell)</b></td></tr>
<tr><td>

```bash
chmod +x run.sh setup_venv.sh
./run.sh
```

</td><td>

```powershell
.\run.ps1
```

</td></tr>
</table>

First run creates `.venv`, installs dependencies and launches the wizard.
Subsequent runs reuse the venv.

<details>
<summary>Prefer manual setup?</summary>

```bash
bash setup_venv.sh        # or: .\setup_venv.ps1  on Windows
.venv/bin/python nutanix_wizard.py
```

</details>

---

## 🏗️ Architecture

```text
┌────────────────────────────┐      HTTPS :9440 (Prism v4 REST)      ┌──────────────────┐
│  🧙 nutanix_wizard.py      │ ─────────────────────────────────────▶ │  Prism Central   │
│  questionary + rich prompts│   GET /clustermgmt/v4.0/config/       │  PC IP / FQDN    │
│  connect → pick → creds →  │   clusters  (listClusters, paged)     └────────┬─────────┘
│  run → results loop        │   GET /.../clusters/{extId} (VIP backfill)     │ registers
└──────┬─────────────────────┘                                               ▼
       │                              ┌─────────────┐   ┌─────────────┐   ┌─────────────┐
       │  SSH :22 (Paramiko, parallel │  PE-01 VIP  │   │  PE-02 VIP  │   │  PC VIP     │
       └──────────────────────────────▶  ncli/ncc/  │   │  ncli/ncc/  │   │  uptime/…   │
                                      │  uptime …   │   │  uptime …   │   │             │
                                      └─────────────┘   └─────────────┘   └─────────────┘
```

### Module map

| Layer | File | Responsibility |
|---|---|---|
| 🎨 **Presentation** | `nutanix_wizard.py` | Guided prompts (`ask_*`), live progress, PASS/FAIL table + panels, export, retry/menu loops. Owns **no** protocol logic. |
| 🌐 **Prism client** | `nutanix_api.py` | `PrismSession` — Basic (`Authorization`) / API-key (`X-ntnx-api-key`) auth, paged `listClusters`, `fetch_cluster` VIP backfill, `extract_ip` for v4 `IPAddress` shapes. |
| 🔌 **Executor** | `ssh_runner.py` | `run_remote_command()` — Paramiko SSH to a cluster VIP, returns `CommandResult(ok, exit_code, stdout, stderr, duration_s)`. Exit code `0` ⇒ PASS. |
| 🚀 **Bootstrap** | `run.sh` / `run.ps1`, `setup_venv.sh` / `setup_venv.ps1` | Create `.venv`, `pip install -r requirements.txt`, launch the wizard. |

### Key design decisions

1. **Two planes, two protocols.** *Discovery* (what exists?) goes through the
   Prism Central v4 REST API; *execution* (run this command!) goes over SSH
   to each cluster VIP — because v4 REST exposes no remote-shell endpoint.
2. **VIP is the execution address.** The API's `network.externalAddress`
   (falling back to `externalDataServiceIp`) is what SSH dials, so one
   floating IP per cluster covers CVM failover.
3. **Parallel + isolated failures.** A `ThreadPoolExecutor` (≤16 workers)
   runs targets concurrently; every failure (auth, timeout, non-zero exit)
   becomes a per-target `FAIL` row instead of aborting the batch.
4. **Secrets stay in memory.** Passwords/API keys are prompt-only values —
   never written to disk. Only command outputs land in export files, and only
   when you explicitly confirm.

---
## 🔄 Process Flow

```mermaid
flowchart TD
    A(["🚀 ./run.sh<br/>or .\\run.ps1"]) --> B["🧰 Bootstrap<br/>.venv + pip install"]
    B --> C[">️ Enter PC IP / FQDN"]
    C --> D{"🔐 Auth method?"}
    D -- "Local user" --> E["👤 Username + 🔑 Password"]
    D -- "API key" --> F["🗝️ X-ntnx-api-key"]
    E --> G["🔒 Skip TLS verify?"]
    F --> G
    G --> H["🌐 Connect + listClusters<br/>type, version, VIP per cluster"]
    H -- "❌ 401/403 or unreachable" --> I["⚠️ Connection failed panel"]
    I --> J{"What now?"}
    J -- "Try again" --> D
    J -- "Change PC address" --> C
    J -- "Quit" --> Z(["👋 Bye!"])
    H -- "✅ Connected" --> K["☑️ Pick target clusters<br/>SPACE toggles, ENTER confirms"]
    K --> L{"👥 Same SSH creds<br/>for all?"}
    L -- "Yes" --> M["🔑 Shared user + pass"]
    L -- "No" --> N["🔑 Per-cluster user + pass"]
    M --> O["$️⃣ Type shell command"]
    N --> O
    O --> P["⚡ Parallel SSH run<br/>progress bar + live PASS/FAIL"]
    P --> Q["📊 Results table + summary"]
    Q --> R{"🔍 Show full output?"]
    R --> S["💾 Save .txt + .json?"]
    S --> T{"What next?"}
    T -- "Run another command" --> O
    T -- "Change clusters / creds" --> K
    T -- "Quit" --> Z
```

**Step-by-step:**

| # | Stage | What happens | Behind the scenes |
|---|---|---|---|
| 1 | 🧰 **Bootstrap** | First run sets up an isolated `.venv` and installs deps. | `run.sh`/`run.ps1` → `setup_venv.*` → `pip install -r requirements.txt` |
| 2 | 🌐 **Connect** | You enter the PC address and pick local-user or API-key login. | `PrismSession.test_connection()` → `GET .../clusters?$page=0&$limit=1`. A 401/403 shows the retry menu. |
| 3 | 📋 **Discover** | All PEs + the PC cluster appear with `[PE]`/`[PC]` tags, VIP, version, availability. | Paged `listClusters` (+ per-cluster `GET` to backfill missing VIPs). |
| 4 | ☑️ **Select** | Tick your targets. | `questionary.checkbox` with all pre-selected and a ≥1 validator. |
| 5 | 👥 **Credentials** | Shared SSH pair *or* per-cluster pairs for the CVMs. | Stored in-memory only; SSH user defaults to `nutanix`. |
| 6 | ⚡ **Execute** | Your command runs on every target **in parallel**. | `ThreadPoolExecutor` → `run_remote_command(vip, …)` per target. |
| 7 | 📊 **Report** | Colour table, summary panel, full-output drill-down, export. | Exit `0` ⇒ `PASS`; anything else ⇒ `FAIL` with stderr/error shown. |
| 8 | 🔁 **Loop** | Run again, retarget, or quit — your call. | Menu loop; `Ctrl+C`/`Esc` exits cleanly at any prompt. |

---

## 📖 Usage

### A typical session

```text
╭──────────────────────────────────────────────────╮
│  Nutanix multi-cluster command runner            │
│  Guided setup: connect > pick clusters > run     │
╰──────────────────────────────────────────────────╯

> Prism Central IP or FQDN:  pc.corp.local

> How do you want to log in to Prism Central?
>   ● Local user + password
>     API key

> Password:  ••••••••

  ⠋ Connecting to pc.corp.local ...  ✔ Connected
  Found 3 cluster(s): 2 Prism Element(s), 1 Prism Central.

> Pick target clusters (SPACE toggles, ENTER confirms):
>   [x] [PE] PE-01  10.0.0.11 | 6.8 | available
>   [x] [PE] PE-02  10.0.0.12 | 7.0 | available
>   [ ] [PC] PC-01  10.0.0.10 | 7.3 | available

> Use the same SSH credentials for all selected clusters?  Yes
> SSH user for all clusters:  nutanix
> SSH password:  ••••••••

$ Shell command to run on every target:  ncli cluster info

  Running on 2 cluster(s) ━━━━━━━━━━━━━━━━ 2/2 0:00:04
  PASS PE-01 (10.0.0.11) (exit=0, 1.8s)
  PASS PE-02 (10.0.0.12) (exit=0, 2.1s)
```

### Results & exports

```
┌────────────────────── Results: ncli cluster info ──────────────────────┐
│ Target            │ Status │ Exit │ Time │ Output (preview)              │
│ PE-01 (10.0.0.11) │  PASS  │    0 │ 1.8s │ Cluster Name : PE-01 …        │
│ PE-02 (10.0.0.12) │  PASS  │    0 │ 2.1s │ Cluster Name : PE-02 …        │
└────────────────────────────────────────────────────────────────────────┘
╭─ Summary ─╮
│ 2 PASS / 0 FAIL │
╰───────────╯
```

Confirm the save prompt and you get timestamped artefacts for tickets/audits:

- `nutanix-cmd-20260921-120400.txt` — human-readable run log
- `nutanix-cmd-20260921-120400.json` — machine-readable (`command`, `summary`, per-target `stdout`/`stderr`/`exit_code`)

### Handy commands to try

| Command | Good for |
|---|---|
| `uptime` | Quick connectivity / load sanity check |
| `ncli cluster info` | Cluster identity, state, redundancy |
| `ncli host ls` | Host inventory per cluster |
| `ncc health_checks run_all` | Full NCC health sweep |
| `cluster status` | Service-level cluster status |
| `aoss --version` / `cat /etc/nutanix/release_version` | AOS version fingerprinting |

### Requirements & permissions

- **Prism Central role** with `View Cluster` (Viewer or above) for the login.
- **SSH (port 22)** from your machine to every target cluster VIP.
- **Python 3.10+** — the launchers create `.venv` automatically.

---

## 📁 Project Structure

```text
nutanix-automation/
├── 🧙 nutanix_wizard.py      # Guided wizard: prompts, progress, results, menus
├── 🌐 nutanix_api.py         # Prism v4 client (auth, listClusters, VIP parsing)
├── 🔌 ssh_runner.py          # Paramiko SSH executor → CommandResult
├── 🚀 run.sh / run.ps1       # Self-bootstrapping launchers (venv + deps + wizard)
├── 🧰 setup_venv.sh / .ps1   # Explicit venv bootstrap
├── 📦 requirements.txt       # questionary, rich, requests, paramiko
└── 📚 v4.0 api namespaces/   # Local Nutanix v4 Swagger reference bundles
```

---

## 🛡️ Security Notes

- Credentials and API keys live **only in process memory** — they are never
  logged, cached, or written to disk.
- `Skip TLS verify` defaults to ON for lab/self-signed certs; turn it **OFF**
  against production Prism Central with a trusted CA.
- SSH uses `AutoAddPolicy` for host keys (operator-convenience default).
  For hardened environments, consider pinning known-host keys.
- Export files contain command **output** — review them before sharing, they
  may include cluster-identifying details.

## 🤝 Contributing

Issues and PRs are welcome!

1. Fork the repo and create a feature branch.
2. Keep the wizard guided and dependency-light (questionary + rich + requests + paramiko).
3. Validate: `.venv/bin/python -m py_compile nutanix_*.py ssh_runner.py` and `bash -n run.sh setup_venv.sh`.

## 📄 License

MIT License — Copyright (c) 2026 Guransh Deol. See [LICENSE](LICENSE).

## 🙏 Acknowledgements

- [Nutanix v4 API reference](https://developers.nutanix.com/) (`clustermgmt`
  `listClusters`) for the discovery contract.
- [questionary](https://github.com/tmbo/questionary),
  [rich](https://github.com/Textualize/rich) and
  [Paramiko](http://www.paramiko.org/) for the terminal experience.

<div align="center">

*Built for Nutanix operators who'd rather answer 6 prompts than write 60 lines of glue.* 🟥

</div>
