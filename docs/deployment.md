# Deployment

## Always-on hosting and Nirmaan sign-in

Streamlit Community Cloud hibernates idle apps after 12 hours. There is no application
setting that disables that hosting policy. For continuous availability, run the supplied
`compose.yaml` on an always-on server behind an HTTPS proxy with WebSocket support.
The container restarts after a process failure or server reboot; the server itself must
remain running. Health checks report readiness and do not disable Community Cloud sleep.

After preparing sanitized source and migrating the existing database and stored files:

1. Create private `.env.production` with the existing production `DATABASE_URL`,
   `STORAGE_ROOT=/private/storage`, trusted `SUITE_PORTAL_URL` and other required secrets.
   Preserve the current database and files; a blank volume is not a migration.
2. Restore stored assets to the `quotation-data` volume and ensure the container user
   can read and write them. Set up backups for both the database and the volume.
3. Run `docker compose up -d --build`; enable Docker on server boot. Point the HTTPS
   proxy at `127.0.0.1:8501` and verify health, sign-in, saved quotations and downloads.
4. Set `QUOTATION_MASTER_URL=https://<quotation-host>/` in the portal's deployment
   environment and redeploy the portal to send launches to the new host. The default
   remains the current Streamlit URL until this is configured.

The app recovers once from an expired launch ticket by returning to the trusted portal
for a fresh one. The portal checks its existing session and current app access again.
If that session expired, Nirmaan asks for sign-in. Repeated failures stop with a
Continue with Nirmaan link instead of redirecting forever. Ticket lifetime remains one
minute and accepted tickets remain single-use. Temporary verification network failures
and HTTP 502/503/504 responses receive up to three attempts; access denials are not retried.

## Deployment checklist

Use Python 3.12, PostgreSQL and a durable private volume. This environment has tested SQLite only; validate PostgreSQL transactions and migrations in staging.

1. Prepare sanitized source with `scripts/prepare_public_source.py`. Do not build from the existing working directory because it contains private runtime files.
2. Install dependencies from `requirements.lock.txt`. Install `backend/requirements.txt` separately only if running the optional FastAPI app. The default Dockerfile runs the original Streamlit interface. `packages.txt` lists system dependencies. The Dockerfile supplies LibreOffice, Tesseract and Liberation fonts.
3. Set `DATABASE_URL=postgresql+psycopg2://...` using your secret manager. Set `STORAGE_ROOT=/private/storage` to a persistent volume writable only by the service account. Back up PostgreSQL and the storage volume together; revision snapshots contain paths to pinned assets.
4. Configure SMTP host/port/username/password/from through private environment variables. SMTP requires STARTTLS. Test recovery delivery to verified employee addresses. Keep bootstrap credentials out of source and remove the password environment variable after initialization.
5. Run `python scripts/initialize_database.py` and `python scripts/migrate.py`. The migration invalidates legacy plaintext reset tokens and adds unique quotation/revision indexing. Resolve any historical duplicate revisions before applying it.
6. Mount two approved clean Word letterheads, city seals, logo and authorized signatories. Configure city paths. Do not expose the storage directory with a static web server or public bucket.
7. Set `LIBREOFFICE_PATH` to the converter binary and verify DOCX-to-PDF conversion under the service account. Install licensed Times New Roman fonts for precise SOP typography. Liberation Serif is a fallback with potentially different pagination. Verify every representative output page before signoff.
8. Configure optional `GROQ_API_KEY` and `AI_MODEL`. Content is sent externally only when an AI action is invoked. Test timeout/quota/error paths without blocking manual entry.
9. Run Streamlit behind HTTPS with WebSocket support. Retain Streamlit XSRF protection. Restrict network access to the intended employees.
10. Test restore from backups, file permissions, simultaneous users, recovery emails, PostgreSQL numbering and conflict handling before going live.

Example container launch after source review:

```bash
docker build -t nirmaan-quotation-master .
docker run --env-file /private/nirmaan.env -v /private/nirmaan:/private -p 127.0.0.1:8501:8501 nirmaan-quotation-master
```

This deployment was not executed in development. Host capacity, SMTP delivery, AI credentials, approved assets and visual fidelity require staging validation. Local files are private persistent filesystem storage, not an implemented cloud object-storage integration.
