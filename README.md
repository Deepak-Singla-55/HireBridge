# HireBridge · Job & Internship Portal

HireBridge is a Django recruitment platform for browsing jobs and internships, applying with a private PDF resume, and managing an employer's recruitment pipeline. It uses Django templates, HTML and CSS for the interface. Local development uses SQLite and private local uploads. Production uses PostgreSQL, Gunicorn, WhiteNoise and a private S3-compatible bucket.

## Features

- Public job search by title, company, description, skills and location, with pay, experience, work mode and job type filters, sorting and nine results per page.
- Candidate profiles, reusable resumes, saved jobs, an application dashboard and transparent skills-based recommendations.
- Employer-owned postings with create, edit, close, reopen and delete actions, plus applicant search and filtering.
- Application tracking through Pending, Under Review, Shortlisted, Interview Scheduled, Selected and Rejected.
- Role and ownership checks, POST-only changes, CSRF protection, duplicate application constraints and authorization-controlled downloads.
- Django admin with role, job and application filters and the standard secure password workflow.

## Stack and project structure

| Path | Responsibility |
| --- | --- |
| `jobportal/` | Settings, middleware, root routing and WSGI/ASGI entry points |
| `accounts/` | Custom user, authentication, profile management and private upload validation |
| `jobs/` | Listings, vacancies, applications, bookmarks, dashboards and recommendations |
| `jobs/templates/` and `accounts/templates/` | Template inheritance and shared forms, cards, badges and dashboard counters |
| `jobs/static/jobs/portal.css` | Responsive layout, typography, controls and status colors |

The existing Django 6.1.3 installation is pinned in `requirements.txt`. The application uses Django's ORM and Python's standard library for matching skills.

### Database relationships

- A user has an employer or candidate role. A candidate can have one profile.
- An employer can own many jobs. A job can receive many applications.
- Each application belongs to a candidate and a job. The database allows one application per candidate per job.
- Bookmarks link candidates and jobs, with one bookmark per pair.
- Applications store their own contact and career details. A default resume is copied into the application so subsequent profile edits affect only future submissions.
- The incremental migrations retain the original tables and values. Pre-existing jobs with no deadline stay open until closed. Pre-existing applications start Pending and retain their original candidate, job and submission date. New forms require the application details and a PDF.

## Run locally

Run these commands from the project folder using the existing Windows virtual environment.

```powershell
$py = ".\env_jobportal\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py manage.py migrate
& $py manage.py runserver
```

Open [HireBridge](http://127.0.0.1:8000/) or [Django admin](http://127.0.0.1:8000/admin/). Create an admin user with `& $py manage.py createsuperuser`.

For a fresh checkout, use a Python release compatible with the pinned Django version. The original environment uses Python 3.14.

```powershell
py -3.14 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py manage.py migrate
& $py manage.py runserver
```

Django reads process environment variables directly. It does not load a dotenv file. For local SQLite, leave `DATABASE_URL` and the `PRIVATE_STORAGE_*` variables unset. Debug mode defaults to on locally, and Django generates a development secret in the ignored `.django-secret` file. `.env.example` lists illustrative production values. Gunicorn runs on Unix, so use Django's `runserver` in Windows development.

## Prepare a GitHub repository

From the project root, initialize Git if needed and review the first staged commit.

```powershell
git init -b main
git status --short --ignored
git add .
git diff --cached --name-only
git diff --cached
```

Stage only project source, migrations, static assets, and documentation. Check that no database, credential, export, uploaded document, or real candidate data appears in the staged files. If you are using an existing repository, review its history as well. A new ignore rule cannot remove a previously tracked file or revoke a leaked credential. After reviewing the staged files and approving publication, commit, create a GitHub repository, add its remote, and push.

```powershell
git commit -m "Prepare HireBridge for Render"
git remote add origin https://github.com/YOUR_ACCOUNT/YOUR_REPOSITORY.git
git push -u origin main
```

## Deploy on Render

1. Provision a Render PostgreSQL database in the same region as the web service and create a private S3 or S3-compatible bucket. Review the plans in the providers' dashboards before creating resources.
2. Create a Render Web Service from the GitHub repository using the native Python runtime. Leave the root directory at the repository root. Render reads Python `3.14.10` from `.python-version` unless you override it with `PYTHON_VERSION`.
3. Enter the commands and environment variables below before deploying. The build installs dependencies, collects versioned static assets, and applies the project's existing migrations. Gunicorn listens on Render's `PORT`.
4. After deploy, check the homepage, static CSS and login. Use a fictional candidate and employer to verify upload, authorized download, and an unauthorized request. Create an admin through a trusted production shell with `python manage.py createsuperuser`, or import your existing accounts using the procedure below.

| Render setting | Value |
| --- | --- |
| Build Command | `bash build.sh` |
| Start Command | `gunicorn jobportal.wsgi:application` |

| Environment variable | Value |
| --- | --- |
| `SECRET_KEY` | Generate a long random secret in Render and keep it stable across deployments. |
| `DEBUG` | Set to `0`. Render detection also forces debug off. |
| `DATABASE_URL` | Use the Render Postgres **internal** URL. Production requires TLS. |
| `PRIVATE_STORAGE_BUCKET` | Name of the private bucket. |
| `PRIVATE_STORAGE_REGION` | Bucket region. For providers that use a generic region, enter the value required by that provider. |
| `PRIVATE_STORAGE_ACCESS_KEY_ID` | Access key for the application identity scoped to this bucket. |
| `PRIVATE_STORAGE_SECRET_ACCESS_KEY` | Matching secret access key. |
| `PRIVATE_STORAGE_SESSION_TOKEN` | Optional token for temporary credentials. Rotate the full credential set before expiration. |
| `PRIVATE_STORAGE_ENDPOINT_URL` | Optional provider HTTPS API endpoint for an S3-compatible service. Leave unset for Amazon S3. |
| `ALLOWED_HOSTS` | Optional comma-separated custom hostnames without schemes or ports. |
| `CSRF_TRUSTED_ORIGINS` | Optional comma-separated custom HTTPS origins, including `https://`. |

Render supplies `RENDER_EXTERNAL_HOSTNAME` and `PORT`. HireBridge automatically allows the Render hostname and adds its HTTPS origin as a CSRF-trusted origin. For custom domains, configure the domain in Render and add the matching entries to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`. The production app uses Render's forwarded HTTPS protocol, secure session and CSRF cookies, HTTPS redirects, and HSTS. [Render Django guide](https://render.com/docs/deploy-django) · [Render PostgreSQL connections](https://render.com/docs/postgresql-creating-connecting) · [Render Python versions](https://render.com/docs/python-version)

Current workflows do not send email. If you enable mail delivery later, configure `SMTP_HOST`, `SMTP_PORT` (defaults to 587 with STARTTLS), `SMTP_USER`, `SMTP_PASSWORD`, and `DEFAULT_FROM_EMAIL`.

### Private object storage

Keep public access blocked and ACLs disabled on the bucket. Keep the bucket's default encryption enabled. Use a scoped identity with `s3:GetObject`, `s3:PutObject`, and `s3:DeleteObject` for objects under `private_uploads/`, plus `s3:ListBucket` on the dedicated bucket so object existence checks can distinguish missing keys from access denied. If you use a customer-managed encryption key, grant the required key permissions to that identity.

The browser only receives authenticated HireBridge download URLs. Django authorizes the candidate or owning employer, then retrieves the file server-side and returns a private, non-cacheable response. WhiteNoise serves collected application assets from `staticfiles/`. It has no access route to the private uploads. Production startup fails if the database or private bucket settings are missing. [Amazon S3 Block Public Access](https://docs.aws.amazon.com/AmazonS3/latest/userguide/access-control-block-public-access.html)

### Move existing data, if needed

Deploying and running migrations creates the PostgreSQL schema. To bring your existing accounts, job records and uploaded documents into it, take a fresh private backup first. Export the data from the local SQLite configuration and restore it into a new, migrated PostgreSQL database before accepting production writes. Preserve primary keys and verify record counts before switching traffic.

```powershell
New-Item -ItemType Directory -Force backups
& $py manage.py dumpdata --natural-foreign --exclude contenttypes --exclude auth.permission --exclude sessions --exclude admin.logentry --output backups/hirebridge-data.json
```

Transfer that private fixture securely to a trusted environment configured with the target PostgreSQL URL and run `python manage.py loaddata /secure/path/hirebridge-data.json`. The fixture contains account password hashes and may contain candidate information. Store it privately. Copy the contents of your local `private_uploads/` folder into the bucket under the `private_uploads/` prefix, preserving each relative filename. Verify an authorized download for imported records and keep the original backup until you have checked the live data.

## Workflows

1. **Employer** — Sign up as Employer, post a job, and open Employer dashboard to edit the details, manage availability, or review applicants. Open a job's Applicants page to download an authorized resume and update status.
2. **Candidate** — Sign up as Job Seeker, edit your profile, and optionally upload a default resume. Browse and save jobs, fill an application, and track its status from My dashboard.
3. **Recommendations** — The dashboard divides the number of matching skills by the number of distinct required skills and displays the percentage, matches and gaps. Matching is case-insensitive and handles comma- or newline-separated skills. The score is only for job discovery.

Salary and stipend values are displayed in INR. The amount uses the unit described by the employer in the posting, so employers should state whether it is monthly, annual or per contract. The deadline includes the entire configured application date.

## Tests

```powershell
& $py manage.py makemigrations --check --dry-run
& $py manage.py check
& $py manage.py test
```

The tests use a separate database and temporary upload directories. They cover authentication, roles, ownership, valid and invalid submissions, legacy-compatible deadlines, private resume access, status changes, bookmarks and recommendations.

## Screenshots

Use fictional demo data in a local instance. Capture the homepage at desktop and mobile widths, a populated employer dashboard, an applicant-management page and a candidate dashboard. Save the images under `docs/screenshots/` and add Markdown image links here. Keep real names, contact information, resumes and credentials out of screenshots and commits.

## Future improvements

- Email notifications for status changes and interview scheduling.
- Explicit compensation periods and multirange salary filters.
- Pagination of long dashboard histories and dedicated review audit trails.

