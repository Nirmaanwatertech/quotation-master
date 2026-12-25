# Nirmaan Quotation Master

A Streamlit web application for **Nirmaan WaterTech Solutions Pvt. Ltd.** to prepare, review, save, and export quotations. It supports Commercial, Miscellaneous, and Plant & Equipment quotations, with employee access control and an administrator dashboard.

## Start the existing application

Run these commands from the project folder:

```bash
source .venv312/bin/activate
streamlit run app.py --server.port 8501
```

Open **http://localhost:8501** in your browser. Sign in with your employee ID or email and password. Stop the server with `Ctrl+C` in its terminal.

For an existing installation, normal startup does not require employee import, database initialization, or demo-data scripts.

For Streamlit hosting, select branch `main` and set the main file path to `streamlit_app.py`. This entry point runs the same original interface as `app.py`.

Employees can open Quotation Master from the Nirmaan software dashboard without entering another password. The portal must deploy its `/api/quotation/launch` and `/api/quotation/verify` routes, and this app must deploy the Suite sign-in changes. `SUITE_PORTAL_URL` defaults to `https://nirmaan-software-eta.vercel.app`; configure it if the portal runs elsewhere. The app verifies each one-minute ticket directly with that trusted portal, removes the ticket from the URL, and records its use to prevent replay. On first access, a missing account is created using the portal-verified name, employee ID and role (DIRECTOR → director, ADMIN → admin, EMPLOYEE → employee). Existing Quotation Master roles, passwords and account restrictions remain in force. Disabled accounts are not reactivated. The portal's staff directory is the company roster: an account takes the portal's employee ID on sign-in, an account stored under an older email is linked when exactly one active account has the same name, and anyone still holding that ID from an older numbering keeps their account under `<ID>-OLD<n>` until their own next sign-in from Nirmaan. New accounts use Suite sign-in without a local password; direct password access requires verified email recovery. Direct visits still offer the regular login. No Suite signing secret or employee password is shared with Streamlit. Signing out of either app does not terminate an already-open session in the other app; Quotation Master's existing 30-minute inactivity timeout still applies.

A new hosted database has no local employee accounts. Add private `[[BOOTSTRAP_EMPLOYEES]]` tables in the Streamlit app's Secrets settings, using the fields shown in `.streamlit/secrets.toml.example`. At startup the app imports these accounts only when the users table is empty. Supply bcrypt password hashes rather than plaintext passwords. Existing passwords and accounts remain unchanged. Keep this configuration out of GitHub.

## Optional full-stack application (FastAPI + React)

The React and FastAPI version is available separately. The original Streamlit interface is the default. Both use the same configured database and storage.

| Part | Technology | Folder |
|---|---|---|
| API | Python FastAPI, reusing `services/`, `documents/`, `extraction/` and `database/` unchanged | `backend/` |
| Web UI | React 18 + TypeScript (Vite), React Router, TanStack Query | `frontend/` |
| Database | SQLite (`nirmaan.db`) locally; PostgreSQL in production via `DATABASE_URL` | — |

**Development** (two terminals, from the project folder):

```bash
.venv312/bin/pip install -r backend/requirements.txt   # first time only
.venv312/bin/uvicorn backend.app.main:app --port 8000 --reload

cd frontend && npm install && npm run dev               # opens http://localhost:5173
```

**Production / single server:** build the UI once, then the API serves it on one port:

```bash
cd frontend && npm install && npm run build && cd ..
APP_SECRET_KEY=<long random value> .venv312/bin/uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000**. Sign in with the same employee ID/email and password as the Streamlit app.

- Sessions use an HTTP-only cookie that expires after 30 idle minutes. Changing or resetting a password signs that account out everywhere.
- Without `APP_SECRET_KEY`, a key is generated once into `backend/.secret_key` (keep it private; it is git-ignored).
- API documentation: **http://localhost:8000/docs**.
- Tests: `.venv312/bin/python -m pytest backend/tests` (API) and `.venv312/bin/python -m pytest tests` (core).

Available in the new app: sign-in and password recovery, dashboard, quotation register with search and filters, new quotations in all three formats, Plant & Equipment vendor upload with page preview, vendor content picking (add, remove, reorder, bullets/numbering, source confirmation), customer and subject details, the plant cover letter, price lines, plant commercial and agreement terms, a pre-download checklist, PDF preview, Word/PDF download, revisions, duplicate and delete, customers, employee administration, and password change.

Still only in the Streamlit app: the detailed per-format editors (manual Commercial and Miscellaneous layouts, editing vendor table cells, plant photo, custom sections, AI language suggestions) and the admin pages for templates, seals, images, standard terms and the register export.

## Features

- Three quotation formats: **Commercial**, **Miscellaneous**, and **Plant & Equipment**.
- Quotation history with editing, revisions, duplication, and deletion according to access permissions.
- Word (`.docx`) generation and PDF export through LibreOffice.
- Plant & Equipment vendor quotation preview, content selection, editing, and ordering.
- Editable paragraphs, headings, bullet/numbered lists, and tables in the Plant & Equipment workflow.
- Device image uploads and a shared **Plant image library** in Miscellaneous and Plant & Equipment.
- Optional AI spelling and grammar review for Plant & Equipment, with suggestions shown before the user accepts changes.
- Administration for employees, templates, seals, plant images, terms, signatories, quotation register, and audit logs.

## First-time installation

### Requirements

| Requirement | Purpose |
| --- | --- |
| Python 3.12 | Application runtime |
| Dependencies in `requirements.lock.txt` and `backend/requirements.txt` | API, database, document, image, extraction, and optional legacy UI libraries |
| Node.js with npm | React frontend build |
| LibreOffice | Word-to-PDF conversion |
| Tesseract OCR | Text extraction from scanned vendor pages |
| Groq credentials, optional | AI suggestions |
| SMTP configuration, optional | Password recovery emails |

Create the environment and install dependencies:

```bash
python3.12 -m venv .venv312
source .venv312/bin/activate
python -m pip install -r requirements.lock.txt -r backend/requirements.txt
```

Alternatively, use `uv`:

```bash
uv python install 3.12
uv venv --python 3.12 .venv312
uv pip install --python .venv312/bin/python -r requirements.lock.txt
```

### Configure and initialize

1. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` on a new installation.
2. Enter the database/storage locations and credentials privately. Keep an existing secrets file when working with an existing installation.
3. Set `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_NAME`, and `INITIAL_ADMIN_PASSWORD` for the initial administrator. There is no default password. Initial passwords must meet the app's password policy.
4. Initialize the schema and apply migrations:

```bash
python -m scripts.initialize_database
python -m scripts.migrate
streamlit run app.py --server.port 8501
```

Initialization preserves an existing administrator's password. Do not run `scripts.load_demo_data` against a live company database.

## Configuration

Environment variables take priority over Streamlit secrets, followed by application defaults.

| Setting or file | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLite or PostgreSQL connection. The hosted app uses the company's Neon database, in its own `quotation` schema: `postgresql+psycopg2://USER:PASSWORD@DIRECT-HOST/neondb?sslmode=require&options=-csearch_path%3Dquotation` (use Neon's direct host, not the `-pooler` one, so the schema setting applies) |
| `STORAGE_ROOT` | Uploaded files, generated documents, and saved assets |
| `LIBREOFFICE_PATH` | LibreOffice executable; common install locations are detected automatically |
| `AI_PROVIDER`, `GROQ_API_KEY`, `AI_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `OPENAI_API_KEY`, `OPENAI_MODEL` | Optional AI provider configuration |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM` | Password recovery email configuration |
| `config/company.yaml` | Company identity and details |
| `config/cities.yaml` | Office details, Word templates, and seals |
| `config/roles.yaml` | Roles and permissions |
| `config/commercial_terms.yaml` | Commercial term alternatives |
| `config/agreement_terms.yaml` | Configured agreement clauses |
| `config/settings.py` | Configuration loading and runtime defaults |

Without an explicit database/storage setting, defaults are:

```text
~/.local/share/nirmaan-quotation-master/nirmaan.db
~/.local/share/nirmaan-quotation-master/storage/
```

An existing installation may instead use `nirmaan.db` and `storage_data/` inside this project. The configured paths determine which data is opened. Changing a path does not migrate existing data.

## Quotation workflows

### AI provider configuration

The AI checks support Groq, Google Gemini or OpenAI. To use OpenAI GPT-6 Luna,
set these top-level entries in `.streamlit/secrets.toml` (not the example file),
or in the Streamlit Cloud app's secrets:

```toml
AI_PROVIDER = "openai"
OPENAI_API_KEY = "your-private-api-key"
OPENAI_MODEL = "gpt-6-luna"
```

For Gemini use `AI_PROVIDER = "gemini"` with `GEMINI_API_KEY` and `GEMINI_MODEL`
(key from Google AI Studio). Restart the app after changing provider or
credentials. Environment variables with the same names override this file.
`AI_MODEL` configures Groq, `GEMINI_MODEL` Gemini and `OPENAI_MODEL` OpenAI.
Never commit the secrets file or paste the key into chat.

### Commercial and Miscellaneous

1. Select **New Quotation** and choose the format and office.
2. Enter customer, reference, date, and subject details.
3. Fill in the format's content, pricing, and selected terms.
4. Review the preview, save the quotation, and export the required files.
5. Reopen saved quotations through **Quotation History**.

Commercial focuses on pricing and commercial terms. Miscellaneous supports its own content and image blocks.

In Commercial, **Check Quotation with AI** shows review findings and field-specific wording
corrections. Compare the current and suggested wording, select the corrections you want,
then click **Apply Selected Changes**. The form and live preview update; click **Save Draft**
to save them. Prices, quotation numbers, dates, client names and contact details remain
manual inputs. A changed quotation requires a fresh AI check before corrections can be applied.

### Plant & Equipment

1. Create a Plant & Equipment quotation and upload the vendor document.
2. Complete the first-page inputs, including the manually entered subject.
3. Review the vendor preview and select the content to include.
4. Edit the selected content, apply formatting, add paragraphs/tables, and rearrange its sequence.
5. Enter selling prices, select commercial terms, and complete agreement/signature details.
6. Review the quotation. Run the optional AI spelling/grammar check and accept only the suggestions you want.
7. Save and download the Word/PDF output.

Only selected vendor content is included in the technical portion. Review extraction results, especially scanned documents, before saving. AI suggestions do not apply automatically; manual editing remains available if AI is unavailable.

Vendor uploads accept PDF, DOCX, PNG, JPG and JPEG files, including component lists with description/model/make/brand/quantity columns and itemised quotations with unit prices. When a recognised component table also contains prices, totals or GST, the preview retains the complete locked source table and offers a selectable **Technical components** copy with the pricing columns and commercial footer removed. Blank continuation descriptions, repeated serial numbers and zero quantities are retained as supplied. Enter selling prices separately. Scanned tables use OCR; inspect each value against the original page before selection.

### Quotation numbering

Use the reference format **`NWTS/FY/Serial No.`**, for example `NWTS/26_27/005`. The company SOP requires allocating the number from the Quotation Master Excel file and announcing it in the WhatsApp team group before use. These are manual steps; the app does not post WhatsApp announcements.

## Plant image library

Administrators can view images under **Administration → Plant Images** and upload through **Add new plant image**.

The gallery reads actual images from:

- `assets/plant_images/` in the project.
- `plant_images/` under the configured `STORAGE_ROOT`.
- Existing valid image paths in the image catalog.

In Miscellaneous or Plant & Equipment, select **Plant image library**, choose an image, inspect its preview, and click **Use this image**. **Upload from device** remains available. Library images attached this way are copied into content-addressed `asset_versions/` storage so later library changes do not change the attached image.

## Employee management

Administrators manage accounts under **Administration → Employees**. Employees can sign in using their employee ID or email. Standard account creation/import without a password requires verified email recovery; SMTP must be configured for that workflow.

### Replace staff using the supplied workbook

The private source workbook is **`Employee Data.xlsx`** in the project root. The replacement script expects these columns on its first worksheet:

```text
Employee ID | Employee Name | Role | Contact Number | Email ID | Password
```

Run deliberately when replacing the staff register:

```bash
python -m scripts.replace_employee_data
```

The script:

- Validates required fields, supported roles, duplicate IDs/emails, and password length.
- Backs up the configured SQLite database under `backups/` before modifying accounts.
- Imports supplied passwords as bcrypt hashes, never as database plaintext.
- Maps Director to `director`, Admin to `admin`, and Technician/Technicion/Sales Executive to `employee`.
- Retains matching identities by name/email; archives old accounts and resolves reused identifiers while preserving historical user records.
- Preserves the main `ADMIN001` administrator account.
- Updates `data/employee_import_template.csv` without including passwords.

This script is a **one-time replacement operation**, not an automatic workbook sync. Rerunning it reapplies the workbook passwords. It currently supports SQLite backups only. Cities are not supplied by this workbook; newly created accounts have no assigned city. Contact numbers remain in the workbook because the application has no employee phone-number field.

For additional accounts, use the admin screen or CSV import:

```bash
python -m scripts.import_employees path/to/employees.csv
```

CSV columns are `employee_id,email,full_name,role,city`. CSV import adds new accounts and reports duplicates; it does not replace the staff register.

## Access and account security

| Role | Main access |
| --- | --- |
| Employee | Create, view, edit, and download own quotations |
| Director | View and download company quotations; access and update Administration modules |
| Administrator | Manage quotations, employees, and configured administrative modules |

Permissions are defined in `config/roles.yaml`. Passwords are hashed with bcrypt. Login failures can lock an account temporarily, and sessions expire after inactivity. Password recovery uses single-use tokens sent to the registered email.

## Files and folders

```text
app.py                 Streamlit entry point
legacy_app.py          Optional legacy Streamlit entry point
frontend/              React + TypeScript interface
backend/               FastAPI application and API tests
ai/                    AI provider and review clients
assets/                Company images, seals, signatures, and logos
config/                Company, city, role, term, and runtime configuration
data/                  Employee CSV import data
database/             Tables, repositories, and migrations
documents/            Word/PDF generation and document formatting
extraction/           Vendor document parsing and OCR
models/               Application data models
quotation_formats/    Format definitions and defaults
services/             Business logic, authentication, and quotation operations
storage/              File storage helpers
ui/                   Screens, editors, admin pages, and components
scripts/              Setup, migration, import, and maintenance commands
tests/                Automated tests and workflow checks
templates/            Office Word templates and manifests
docs/                 Detailed workflow and implementation documentation
backups/              Database backup files
output/               Development previews and review artifacts
```

Uploaded vendor files and generated quotations are stored beneath the configured storage root. Customer/project folders include **Quotation Inward** and **Quotation Outward**; final PDFs are also stored under **Quotation Master**. Saved quotations include revision snapshots and asset references.

## Backup and maintenance

Back up the configured database **and its associated storage root**, along with configuration, templates, and company assets. A database-only backup does not include uploaded or generated files. For SQLite, stop the app before copying the database manually, or use SQLite's backup API for a consistent live backup.

Keep databases, uploaded vendor documents, employee workbooks, secrets, and generated quotations private. The employee workbook contains credentials; do not commit or publish it. Preserve `backups/` until their retention period is agreed.

Caches such as `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, and `.DS_Store` can be removed. Do not delete databases, storage folders, templates, assets, or the active virtual environment as general cleanup.

To prepare an allowlisted source copy for publication:

```bash
python -m scripts.prepare_public_source /absolute/new/path/nirmaan-public-source
```

Inspect the resulting copy before sharing it. Supply private company assets and runtime configuration separately.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| App does not start | Activate `.venv312`, install dependencies, and run Streamlit from the project root |
| Port 8501 is already in use | Stop the existing app terminal, or choose another `--server.port` |
| Old data or an empty register appears | Check `DATABASE_URL` and `STORAGE_ROOT`; changing paths opens different data |
| PDF export fails | Confirm LibreOffice is installed and `LIBREOFFICE_PATH` is correct |
| Scanned vendor text is missing | Confirm Tesseract is installed and review OCR results |
| Plant image is missing | Check the image folders and file paths; refresh the app |
| Password recovery is unavailable | Configure SMTP and verify the employee's registered email |
| AI review is unavailable | Check provider configuration, credentials, model availability, and rate limits; continue manual editing |
| A save reports a version conflict | Reopen the latest quotation revision before making further edits |
| UI still shows old code | Restart Streamlit and refresh the browser |

Default server health endpoint: `http://localhost:8501/_stcore/health`.

To start the optional legacy interface: `.venv312/bin/streamlit run legacy_app.py --server.port 8501`.

## Development checks

With the environment activated:

```bash
python -m pytest -q --disable-warnings
python -m compileall -q ai config database documents extraction models quotation_formats services storage ui scripts
```

Use temporary databases/storage for development or smoke checks. Tests do not replace visual review of generated Word/PDF documents after document-layout changes.

## Further documentation

- [Commercial quotation workflow](docs/commercial_quotation.md)
- [Plant & Equipment review](docs/plant_equipment_review.md)
- [Application presentation and image picker changes](docs/app_presentation_review.md)
- [General workflows](docs/workflows.md)
- [SOP rules](docs/sop_rules.md)
- [Database design](docs/database_design.md)
- [Template specification](docs/template_specification.md)
- [Deployment guidance](docs/deployment.md)
- [Validation notes](docs/validation.md)

Detailed review documents may describe earlier development stages. Use the current code and configuration when verifying a specific behavior.
