# Church Member Management

Initial monorepo structure for a church member management system.

## Services

- `web/`: Django web application

## Requirements

- Docker
- Docker Compose

## Local development

1. Copy the environment file:

   ```bash
   cp .env.example .env
   ```

2. Build and start the containers:

   ```bash
   docker compose up --build
   ```

3. Optionally create an admin user:

   ```bash
   docker compose exec web uv run python manage.py createsuperuser
   ```

4. Open the application:

   - Home page: http://localhost:8000/
   - Admin: http://localhost:8000/admin/
   - Accounts: http://localhost:8000/accounts/login/

### Local reports with Metabase

Open http://localhost:3000/ and complete the initial setup. To add the local MDC
database as a reporting source, choose **PostgreSQL** and enter host `db`, port
`5432`, and the values of `DATABASE_NAME`, `DATABASE_USER`, and
`DATABASE_PASSWORD` from your local `.env`.

The `metabase_data` volume stores local accounts, saved questions, and dashboards
between container recreations.

### Metabase in Dokploy

The `metabase` service in `mdc / production` uses the Dokploy Metabase template.
It sets `MB_SITE_LOCALE=pt-BR` and stores its metadata in `metabaseappdb` on
the project's managed PostgreSQL instance (`db`). Django continues to use
`mdcdb` on the same instance. The service listens on internal port `3000`.

In Dokploy's **Project Environment** for `mdc`, `DATABASE_URL` is Django's
existing connection, and `DATABASE_HOST`, `DATABASE_PORT`,
`METABASE_DATABASE_NAME`, `METABASE_DATABASE_USER`, and
`METABASE_DATABASE_PASSWORD` configure Metabase's metadata connection.
Each service references the relevant values with `${{project.VARIABLE_NAME}}`.
Include both `mdcdb` and `metabaseappdb` in the PostgreSQL backup routine.

Configure restricted HTTPS access before completing the first-admin setup,
and use a dedicated read-only credential for the separate MDC reporting source.

After connecting and syncing the MDC database, apply Portuguese field names and
hide technical or personal fields from the visual query builder. Create an
administrator API key in **Admin → Settings → Authentication → API Keys**, then
run from the host (requires Python 3):

```bash
just metabase config https://metabase.example.com "$METABASE_API_KEY"
```

You can pass the key directly, or set `METABASE_API_KEY` and omit the key argument
to keep the value out of command-line arguments and shell history. If multiple
connections contain `public.members_member`, pass the exact connection name as
the final argument, e.g. `just metabase config http://localhost:3000 "" "MDC Local"`
with `METABASE_API_KEY` set. The command can be run again after a schema change.
Field visibility is a display setting; restrict sensitive data at the database
level when granting client access.

## Development workspace

This project uses Herdr to organize the development workspace. Herdr must be
installed on your system and available in `PATH`.

There is no project-specific Herdr layout file. Start Herdr from the repository
root and let it create or attach to the workspace normally:

```bash
just workspace
```

You can also run Herdr directly from the repository root:

```bash
herdr
```

Use Herdr to manage interactive workspace processes such as `nvim`, `opencode`,
`lazydocker`, and `lazygit`. These programs must be installed and available in
`PATH`.

The `justfile` remains the project task runner for repeated project commands.

## Useful commands

Build the local development stack:

```bash
just build
```

Run database migrations:

```bash
just mng migrate
```

Run Django checks:

```bash
docker compose exec web uv run python manage.py check
```

Run tests:

```bash
just test
```

Run the scheduled birthday report processor manually:

```bash
docker compose exec web uv run python manage.py process_scheduled_birthday
```

Build the production image locally:

```bash
just prod-build
```

## Legacy member consolidation

Generate reviewable fixture artifacts without running migrations or writing to
the database:

```bash
docker compose run --rm \
  -e DJANGO_RUN_MIGRATIONS=false \
  web uv run python manage.py consolidate_legacy_members \
  --spreadsheet extras/source.xlsx \
  --pdf-dir extras/pdf \
  --output-dir extras/output \
  --pk-base 1000000
```

The output directory must be empty. Review `consolidation_report.json` and
`consolidation_summary.json` before importing anything. Confirm that the member
PK range recorded under `fixture_identity` is free in the destination database;
`loaddata` can update an existing member with the same explicit PK. Existing
CPFs must also be checked because the model enforces their uniqueness.

Load the approved fixture as a separate operation:

```bash
python manage.py loaddata extras/output/members_fixture.json
```

The fixture intentionally leaves `photo` empty. After loading it, validate the
staged-photo association without writes:

```bash
just mng upload_legacy_member_photos \
  --manifest extras/output/photo_manifest.json \
  --photos-dir extras/output/staged_photos \
  --dry-run
```

Inspect `photo_upload_report.json`, then repeat without `--dry-run` to upload
the approved photos through the configured Django storage. Existing member
photos are preserved unless `--replace` is supplied explicitly.

## Container startup

The Docker images use `web/entrypoint.sh` before the configured container
command. By default, the entrypoint does not run database migrations.

Migrations run only when `DJANGO_RUN_MIGRATIONS` is explicitly set to `true`:

```sh
if [ "${DJANGO_RUN_MIGRATIONS:-false}" = "true" ]; then
  python manage.py migrate --noinput
fi
```

The local `compose.yaml` sets `DJANGO_RUN_MIGRATIONS: "true"` for the `web`
service, so local containers apply pending migrations before starting Django's
development server. In production, configure `DJANGO_RUN_MIGRATIONS=true` only
on the application service responsible for running migrations. Do not set it on
future worker, queue, or maintenance services unless they are intentionally
responsible for migrations.

After the optional migration step, the entrypoint delegates to the container
command with `exec "$@"`. The production image keeps Gunicorn as the default
`CMD`.

## Production email

The app reads email settings from environment variables. Local development uses
the console email backend by default.

For Resend SMTP in production, configure:

```env
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.resend.com
EMAIL_PORT=587
EMAIL_HOST_USER=resend
EMAIL_HOST_PASSWORD=re_your_resend_api_key
EMAIL_USE_TLS=1
EMAIL_USE_SSL=0
DEFAULT_FROM_EMAIL=Comuna Bristol <noreply@your-domain.com>
SERVER_EMAIL=Comuna Bristol <noreply@your-domain.com>
```

The sender domain must be verified in Resend before production emails can be
delivered.

## Monthly birthday reports

Administrators and staff users can configure monthly birthday reports at:

```text
/settings/birthdays/
```

The feature stores a JPEG image generated from a Django HTML template and sends
it as an e-mail attachment to the configured recipients. Staff access is checked
by Django before the report is redirected to a short-lived private media URL.

Scheduling is intentionally external. Configure cron, Dokploy scheduled jobs, or
another infrastructure scheduler to run:

```bash
python manage.py process_scheduled_birthday
```

The command is safe to run repeatedly. It processes the current calendar month
once the configured send day reaches 02:00 in Django's timezone. The default
send day is the 1st; if a configured day does not exist in a shorter month,
the report is due on that month's last day. The database prevents duplicate
automatic reports for the same month. Manual generation from the settings page
can create another report for the current month at any time.

When upgrading from weekly reports, the migration sets the new send day to the
1st and preserves recipients, the automatic-send setting, and report history.
If automatic sending is enabled, the next scheduled command can generate the
current month's report immediately, even if weekly reports already exist for it.

Birthday images are rendered with Playwright Chromium. The Docker images install
the Python `playwright` package, Chromium, and the required system libraries
during build with:

```dockerfile
playwright install --with-deps chromium
```

When a member has a photo, the temporary HTML used by Playwright references the
same short-lived presigned URL used by the member list. The generated JPEG stores
only rendered pixels, never the URL or its signature.

The entrypoint remains responsible only for normal container startup and optional
migrations; it does not run the birthday scheduler.

## Member photos and media storage

Local development uses Django filesystem media storage by default. Uploaded
member photos are stored under `web/mediafiles/` and served by Django only when
`DJANGO_DEBUG=1`.

To use a RustFS/S3-compatible service with private member photos, keep RustFS as
a separate service and enable S3 explicitly. Uploaded files stay private in the
bucket, and `django-storages` generates short-lived presigned URLs when Django
renders `member.photo.url` in authenticated pages.

```env
DJANGO_USE_S3=1
AWS_ACCESS_KEY_ID=your-access-key
AWS_SECRET_ACCESS_KEY=your-secret-key
AWS_STORAGE_BUCKET_NAME=mdc-media
AWS_S3_ENDPOINT_URL=https://s3.faramir.com.br
AWS_S3_REGION_NAME=us-east-1
AWS_S3_ADDRESSING_STYLE=path
AWS_S3_SIGNATURE_VERSION=s3v4
AWS_QUERYSTRING_EXPIRE=300
```

The bucket named in `AWS_STORAGE_BUCKET_NAME` must exist before the first upload.
The example bucket name is `mdc-media`; change it through the environment for
each deployment. Uploaded media is stored with the `media/` prefix inside the
bucket.

For presigned URLs, `AWS_S3_ENDPOINT_URL` must be reachable both by the Django
container and by users' browsers. Do not set it to an internal-only Docker host
such as `http://rustfs:9000`, because generated URLs would contain that internal
hostname. In Dokploy, use the public HTTPS RustFS API endpoint, for example
`https://s3.faramir.com.br`.

Signed URLs and no object ACL are enforced by the application. Do not add public
bucket policies. The Django access key needs `s3:GetObject` and `s3:PutObject`
for `arn:aws:s3:::mdc-media/media/*`; browser access uses URLs that expire after
`AWS_QUERYSTRING_EXPIRE` seconds.

### RustFS endpoint behind Cloudflare and Dokploy

The S3 API hostname must accept signed `GET`, `HEAD`, `PUT`, `POST`, and `DELETE`
requests. `HeadObject` is used by Django when it reads a stored file. A `403` for
`HeadObject` while `GetObject` works indicates a proxy problem, not a Django
permission problem.

For `s3.faramir.com.br`, prefer a Cloudflare **DNS only** record pointing to the
Dokploy host. This does not make bucket objects public: unsigned requests still
receive `403`. If Cloudflare proxying is required, add a bypass rule for this
hostname and disable WAF, bot, cache, and URL transformation rules that can alter
S3 methods, headers, paths, or query strings.

In Dokploy, route `s3.faramir.com.br` through Traefik directly to the RustFS S3
API port, not the admin console. The router must preserve the original `Host`,
`Authorization`, `x-amz-*` headers, full path, and query string. Do not apply a
prefix-stripping, method-filtering, authentication, or cache middleware. The
equivalent Traefik service behavior is:

```text
Host(`s3.faramir.com.br`) -> RustFS S3 API :9000
passHostHeader=true
```

Traefik reaches the RustFS container on its Docker network, so the RustFS
Compose does not need a `ports:` mapping for `9000`. Keep
`RUSTFS_ADDRESS=0.0.0.0:9000` inside the container. Binding a published port to
the host's LAN IP can break deployments when DHCP changes that address.

After deployment, verify from the Django container using the application access
key. This must succeed:

```sh
aws --endpoint-url "$AWS_S3_ENDPOINT_URL" s3api head-object \
  --bucket mdc-media \
  --key "media/birthday_reports/2026/08/aniversariantes_2026-08-10_2026-08-16.jpg"
```

An unsigned request to that same object URL must still return `403`.

## Sentry

The app can report errors to Sentry when `SENTRY_DSN` is configured. Leave
`SENTRY_DSN` empty to disable Sentry, which is the default for local
development.

Create a Django project in Sentry, copy the DSN, and configure these environment
variables in `.env` for local usage or in Dokploy for production:

```env
SENTRY_DSN=https://examplePublicKey@o0.ingest.sentry.io/0
SENTRY_ENVIRONMENT=production
SENTRY_TRACES_SAMPLE_RATE=0.1
SENTRY_SEND_DEFAULT_PII=0
```

`SENTRY_TRACES_SAMPLE_RATE` controls performance tracing. Use `0.0` to disable
tracing or a small value such as `0.1` in production to sample 10% of requests.
Keep `SENTRY_SEND_DEFAULT_PII=0` unless sending user-identifying data to Sentry
is intentional and approved.

To test the integration locally, configure `SENTRY_DSN` and start the app with
`DJANGO_DEBUG=1`. Then open:

```text
http://localhost:8000/sentry-debug/
```

This route intentionally raises an error and only exists when `DEBUG` is enabled.
The error should appear in the configured Sentry project.

## CI/CD

GitHub Actions runs the test suite on pull requests and pushes to `main` using `.github/workflows/ci.yml`.

When CI succeeds for a push to `main`, `.github/workflows/push-image.yml`
builds `web/Dockerfile` and publishes the image to GitHub Container Registry as
`ghcr.io/pcampos119104/mdc:latest` and
`ghcr.io/pcampos119104/mdc:sha-<commit>`. After the image and its provenance
attestation are available, the workflow requests a deployment from the Dokploy
Compose API.

Production database migrations are not moved to GitHub Actions; they are handled
by the container startup flow when `DJANGO_RUN_MIGRATIONS=true` is configured
for the application service.

### Dokploy production deployment

The production service definition is versioned in `compose.prod.yml`. Configure
the Dokploy Compose service to use that file instead of an inline Compose
definition, and disable Dokploy Auto Deploy. GitHub Actions triggers the deploy
only after publishing a validated image.

Create a GitHub environment named `production` with:

- `DOKPLOY_URL` as an environment variable containing the Dokploy base URL,
  including `https://` and without `/api`;
- `DOKPLOY_COMPOSE_ID` as an environment variable containing the Compose
  service identifier;
- `DOKPLOY_API_KEY` as an environment secret.

The Compose file uses `ghcr.io/pcampos119104/mdc:latest` by default and always
pulls it during deployment. To pin or roll back production, set `APP_IMAGE` in
Dokploy to an immutable `ghcr.io/pcampos119104/mdc:sha-<commit>` tag. Remove the
override to resume deployments from `latest`.

Keep all Django, database, email, Sentry, and S3 values configured in Dokploy.
The existing PostgreSQL service, RustFS service, external `dokploy-network`, and
host directory mounted at `/app/importacao` are not managed by this Compose
file.
