# Isolated Seat Templates (`remote_seat` · Plan B & Plan C)

When a target application ignores focus-safe background messages (e.g. DirectX games,
full custom-rendered canvases without CDP, or untrusted workloads), connect `icon-control`
to an isolated `seat-agent` via `seat_call`:

## 1. Windows VM Seat (Works on Windows Home & Pro — 100% App Compatibility)

Inside a VirtualBox / QEMU / VMware Windows VM:

```powershell
# 1. Install icon-control inside the VM
pip install -e .

# 2. Initialize credentials and add a client token
icon-control init
icon-control client-add --client-name host-proxy

# 3. Start the seat agent inside the VM (bind to the host-only/NAT adapter)
$env:ICON_CONTROL_POLICY = "local"
icon-control seat-agent --host 0.0.0.0 --port 8765
```

From the host MCP client:

```json
{
  "tool": "seat_call",
  "arguments": {
    "action": "connect",
    "url": "http://127.0.0.1:8765",
    "token": "<token-from-host-proxy.token>",
    "kind": "vm"
  }
}
```

Then forward any of the 102 MCP tools via `seat_call(action="call", tool="...", arguments={...})`.

## 2. Docker / WSL2 Sandbox (Linux GUI / Headless Browser)

```powershell
docker build -f tools/sandbox/Dockerfile.seat -t icon-control-seat:1.5.0 .
docker run --rm -p 127.0.0.1:8765:8765 icon-control-seat:1.5.0
```

## 3. Windows Pro / Enterprise / Education Child Session (Reserved for v1.5.0 Round 2)

Run `python doctor.py` to check whether your Windows edition supports RDP Child Sessions.
Windows Home editions do not support Child Sessions natively; use `bg_window` (L1) + `cdp_browser` (L2)
or a local VM/Docker `remote_seat` (L3) instead.
