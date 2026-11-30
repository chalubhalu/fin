# Windows 10 Home Server Deployment Guide (Docker Desktop + Tailscale Serve)

This guide deploys **Fin** on your **Windows 10** home server alongside existing Docker apps (e.g., media apps) and your Home Assistant VM, exposing it securely to both partners' laptops and phones over **Tailscale Serve (HTTPS)** with **zero open LAN or router ports**.

---

## 1. Prerequisites on Windows 10

1. **Docker Desktop for Windows** (WSL2 backend enabled).
2. **Tailscale for Windows** signed into your tailnet (`tailscale status` succeeds).
3. **Enable Tailscale HTTPS Certificates** in the Tailscale Admin Console (`DNS -> Enable HTTPS`).

---

## 2. Create & Harden the Host Vault Directory (`icacls` NTFS ACLs)

Because Windows 10 hosts other Docker containers and SMB shares, POSIX `chmod 0600` inside a container does not protect the host folder from other Windows processes. Lock `C:\FinData` with strict NTFS ACLs:

```powershell
# Run in elevated PowerShell
mkdir C:\FinData
icacls C:\FinData /inheritance:r
icacls C:\FinData /grant:r "$env:USERNAME:(OI)(CI)F" "SYSTEM:(OI)(CI)F"
# Verify only your user and SYSTEM have access (no Users / Everyone / SMB shares)
icacls C:\FinData
```

---

## 3. Configure & Start the Hardened Container

Create a `.env` file next to `docker-compose.yml` (never commit `.env`):

```env
FIN_DEPLOYMENT_MODE=remote
FIN_REMOTE_PROXY=tailscale_serve
FIN_PUBLIC_ORIGIN=https://fin.<your-tailnet>.ts.net
FIN_HOST_DATA_DIR=C:\FinData
FIN_IDLE_TIMEOUT_SECONDS=900
```

Build and start the container:

```powershell
docker compose up -d --build
```

Verify the container binds **only** to `127.0.0.1:8420` and passes healthchecks:

```powershell
docker compose ps
curl.exe -H "Host: 127.0.0.1:8420" http://127.0.0.1:8420/api/v1/health
```

---

## 4. Expose Over Tailscale Serve (HTTPS)

Run once on the Windows 10 host:

```powershell
tailscale serve --bg 8420
tailscale serve status
```

Tailscale Serve terminates TLS 1.3 with an automatic Let's Encrypt certificate (`https://<machine-name>.<your-tailnet>.ts.net`) and forwards traffic exclusively to `127.0.0.1:8420`.

---

## 5. Encrypted Backups & Restore Drill (`SEC-34`)

1. Open **Settings -> Encrypted Backup** in Fin and click **Download Encrypted Backup** (`.finbackup`, AES-256-GCM encrypted).
2. Store the `.finbackup` file on an external drive or cloud backup, and keep your vault passphrase / offline recovery key in your password manager.
3. Periodically test integrity via **Settings -> Verify Backup** (`POST /api/v1/vault/backup/verify`) without touching your live database.
