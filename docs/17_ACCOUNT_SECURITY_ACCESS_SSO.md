# TravelHub — Accounts, email recovery & Cloudflare Access SSO

**Audience:** TravelHub PC operator on Windows + Ubuntu WSL2 + Docker. All commands run from project root in Ubuntu WSL. Features require migration `0011_account_security`. Cloudflare Quick Tunnel `--allowed-mail` is **NOT** Cloudflare Access SSO.

## Available features

- Admin **Users and roles**: create/manage ADMIN (SUPER_ADMIN only), STAFF and CUSTOMER according to role permissions; change passwords and deactivate accounts; no automatic elevation to SUPER_ADMIN.
- **My account & security** (Admin `/account`, User `/my/account`): edit display name, change own password with current password, list last 50 refresh sessions, end one session or sign out everywhere.
- **Forgot password** and **Reset password** on both frontends. The token is random, only its SHA-256 hash is stored in PostgreSQL, expires in 20 minutes and is consumed once. Same response for known/unknown email; existing-account throttle of 2 minutes. Changing/resetting password revokes refresh tokens and immediately invalidates access tokens via `auth_version`.
- **Cloudflare Access SSO**: optional, off by default. Only accepts a signed RS256 application assertion with pinned team issuer and audience and a pre-existing active SUPER_ADMIN whose email matches the configured Master. Does not create accounts or roles.

## 1. Backup and migration (required)

```bash
cd /mnt/c/Users/Khanh/Desktop/ANY/travelhub-copilot-docs
git status
git pull --ff-only origin main
dc() { docker compose -f docker-compose.yml -f docker-compose.pc-tunnel.yml "$@"; }
mkdir -p backups
docker compose exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > backups/before-account-security.dump
test -s backups/before-account-security.dump || { echo "Backup failed"; exit 1; }
dc build backend public-web admin-web
dc up -d --no-build db backend public-web admin-web
dc exec backend alembic current
dc exec backend alembic heads
# Only after confirming backup and reviewing migration 0011:
dc exec backend alembic upgrade head
dc exec backend alembic current
```

Never `docker compose down -v`. Save backups outside Git. Don't use real customer data while smoke testing.

## 2. Create the first Master once, if none exists

The first SUPER_ADMIN can be provisioned by a trusted **local Docker operator** using an interactive password prompt:

```bash
dc exec backend python -m scripts.provision_master --email nguyenquockhanh16032k@gmail.com
```

Requires backend database migration already applied. Password is typed interactively (at least 12 characters) and is never pasted into shell history. The script **refuses** to create a second SUPER_ADMIN or promote an existing email. If a master account already exists, don't run the bootstrap again. For an **existing active SUPER_ADMIN** when SMTP has not been configured yet, a trusted PC operator may reset its password interactively:

```bash
dc exec backend python -m scripts.reset_master_password --email nguyenquockhanh16032k@gmail.com
```

This is an **offline emergency recovery tool**, not an Internet endpoint. It only changes the password for an existing active SUPER_ADMIN, logs the action and invalidates existing access/refresh sessions. It never creates roles or elevates a non-admin account. The operator needs local Docker access and must not share its privileges.

If neither the email nor role exists, the script refuses to proceed. Cloudflare email verification alone does not grant TravelHub roles.

## 3. Enable email password recovery (SMTP)

Edit **local untracked** `.env` with legitimate SMTP credentials; never put them in Git, screenshots or chat:

```dotenv
SMTP_HOST=smtp.your-provider.example
SMTP_PORT=587
SMTP_USERNAME=your-smtp-username
SMTP_PASSWORD=your-app-specific-password
SMTP_FROM_EMAIL=travelhub@your-sender.example
SMTP_STARTTLS=true
PASSWORD_RESET_URL=https://YOUR-CURRENT-USER-URL.trycloudflare.com/reset-password
```

`PASSWORD_RESET_URL` must be an HTTPS URL ending in `/reset-password` serving **frontend-user**, even for Admin account resets. It can be your stable public User domain later. If using Quick Tunnel, the URL can **change every restart**: update `.env` and recreate only backend after URL changes (`dc up -d --force-recreate backend`). Existing password-reset email links pointing to an old tunnel URL may stop working. Do not point password resets to Admin URL.

If SMTP is not configured, the forgot-password API still returns a neutral answer but **does not send email** (fail-closed). Verify actual mail delivery using a test account and inspect spam. SMTP credentials should be an app-specific password, with verified sender/domain at your provider. For production, use a transactional email provider and external abuse/rate limiting; the built-in 2-minute per-account throttle alone is not enough at Internet scale.

Public User Nginx permits only the explicitly authorized password and account endpoints; Admin management APIs remain blocked on the User hostname.

## 4. Cloudflare Access Master SSO — future/optional

**Do not enable with your current `trycloudflare.com` Quick Tunnel / `--allowed-mail` workflow.** That mode protects the Admin URL by OTP but does not supply TravelHub a verifiable `Cf-Access-Jwt-Assertion` identifying the user. Thus the second TravelHub password login remains necessary today.

To enable automatic Master SSO:

1. Create a **Cloudflare Access self-hosted application** for a **stable Admin hostname/domain**, protected by a verified One-Time PIN/email or supported identity provider. Grant access to the intended Master identity only.
2. Record **Team issuer** `https://YOUR-TEAM.cloudflareaccess.com` and the **application AUD tag** shown by Cloudflare Access. Do not confuse AUD with tunnel ID or account ID.
3. Ensure the verified Master email is already an active `SUPER_ADMIN` in TravelHub DB.
4. Set in the local `.env`:
   ```dotenv
   CLOUDFLARE_ACCESS_SSO_ENABLED=true
   CLOUDFLARE_ACCESS_ISSUER=https://YOUR-TEAM.cloudflareaccess.com
   CLOUDFLARE_ACCESS_AUDIENCE=YOUR-CLOUDFLARE-ACCESS-APPLICATION-AUD
   CLOUDFLARE_ACCESS_MASTER_EMAIL=nguyenquockhanh16032k@gmail.com
   VITE_ADMIN_ACCESS_SSO_ENABLED=true
   ```
5. Recreate backend and **rebuild Admin frontend**, since Vite's feature flag is compile time:
   ```bash
   dc up -d --build backend admin-web
   ```
6. Open the *Access-protected Admin domain* in a fresh private window. Complete identity verification. TravelHub attempts `POST /api/v1/auth/access-sso` and automatically enters the Dashboard only when the signed assertion and database authorization are valid. Regular password login remains available as backup.

Backend fetches public JWKS keys only from the pinned Cloudflare team issuer, verifies RS256 signature and `iss`, `aud`, `exp`, then compares the signed email to the configured Master and checks active `SUPER_ADMIN` in DB. Arbitrary `Cf-Access-Authenticated-User-Email` headers, emails entered by a browser, and unsigned JWTs are rejected. The public User hostname does **not** expose the SSO endpoint.

**Never** remove OTP from Admin Quick Tunnel to attempt SSO. If the real Cloudflare Access assertion is absent or validation fails, the code refuses to issue a TravelHub session. If no stable Access domain is available, leave all SSO flags false and use the normal 2-step login.

See Cloudflare's signed-token documentation:
- https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/
- https://developers.cloudflare.com/cloudflare-one/tutorials/fastapi/

## 5. End-to-end checks before public use

- `GET /api/v1/auth/me` returns current profile for a valid TravelHub token; anonymous requests get 401.
- Change password: current password required; old access/refresh tokens become unusable immediately; re-login with new password.
- Forgot password: nonexistent and existing emails get same 202 response. Confirm real SMTP delivery, reset link one-use / 20-minute expiry, replay returns 400.
- Admin Users: SUPER_ADMIN manages ADMIN, STAFF and CUSTOMER; ADMIN manages STAFF and CUSTOMER; no role escalation.
- User hostname `/api/v1/users`, `/api/v1/admin/tours`, `/api/v1/auth/access-sso` must return **404**.
- Admin Quick Tunnel OTP is still required until a real Cloudflare Access application is configured; confirm in private browser on an external 4G/5G device.
- Docker/status checks remain on localhost; never publish port 8765, backend:8000 or PostgreSQL:5432.

**Reminder:** GitHub CI proves tests/builds on an isolated runner. It cannot test your SMTP account, actual Cloudflare Access configuration, local PostgreSQL migration or external mobile connection.
