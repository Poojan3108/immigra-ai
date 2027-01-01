# Deploying Immigra.ai to Vercel

The app runs on Vercel as one Python function (FastAPI), next to the Supabase database. The repository already holds everything Vercel needs:

| File | What it does |
|---|---|
| `index.py` | The entry point Vercel looks for. It loads the app from `app/main.py` |
| `.python-version` | Python 3.13, the version the tests run on |
| `requirements.txt` | Packages Vercel installs |
| `vercel.json` | Runs the app in Portland (`pdx1`), next to the database in Supabase's US West (Oregon) region, and sets the four daily jobs |
| `.vercelignore` | Leaves tests, docs, scripts, migrations and the design file out of the deployment |

## Steps

### 1. Push the code to GitHub

Vercel deploys from the GitHub repository `Poojan3108/immigra-ai`. The latest work must be committed and pushed first.

### 2. Create the Vercel project

1. Sign in at https://vercel.com with GitHub (the free Hobby plan is enough to start).
2. **Add New → Project**, pick `immigra-ai`, and import it.
3. Framework preset: **Other** (Vercel finds `index.py` itself). Leave the build and output settings empty.
4. Before the first deploy, add the environment variables below, then **Deploy**.

### 3. Environment variables (Project → Settings → Environment Variables)

Copy the values from your local `.env`, except where the table says otherwise. Never paste them anywhere else.

| Name | Value |
|---|---|
| `APP_ENV` | `production` (turns on secure cookies) |
| `APP_URL` | The site address Vercel gives you, for example `https://immigra-ai.vercel.app` (used in email links) |
| `GROQ_API_KEY` | From `.env` |
| `SUPABASE_URL` | From `.env` |
| `SUPABASE_ANON_KEY` | From `.env` |
| `SUPABASE_SERVICE_ROLE_KEY` | From `.env` |
| `DATABASE_URL` | From `.env` |
| `CRON_SECRET` | A new long random value (at least 32 characters). Vercel sends it to the daily jobs, and the app refuses job calls without it |
| `GOVINFO_API_KEY` | From `.env` |
| `ADMIN_EMAIL` | The address that should get watcher alarms |
| `EMAIL_PROVIDER` | `log` for now (sends nothing). Change to `resend` once an email provider and sending domain are set up, with `RESEND_API_KEY` and `EMAIL_FROM` |

After changing a variable, redeploy for it to take effect.

### 4. Point Supabase sign-up emails at the site

Supabase dashboard → **Authentication → URL Configuration**:

- **Site URL**: the same address as `APP_URL`.
- **Redirect URLs**: add it there too.

Otherwise the confirmation link in sign-up emails points to `localhost`.

### 5. Check it works

- `https://<your-site>/health` should answer `{"status":"ok","environment":"production"}`.
- Create an account, confirm the email, log in, and open each box on the home page.
- Vercel → Project → **Settings → Cron Jobs** should list the four jobs.

## The daily jobs

Vercel's Hobby plan runs each job once a day, at some point within the hour set (times are UTC):

| Job | Time (UTC) | What it does |
|---|---|---|
| `/tasks/watch` | 13:00 | Reads the Federal Register, stores rule changes for review, explains up to 2 |
| `/tasks/send-reminders` | 14:00 | Deadline reminder emails (only for people who turned them on) |
| `/tasks/send-alerts` | 15:00 | Emails about reviewed and approved rule changes |
| `/tasks/watcher-health` | 17:00 | Emails `ADMIN_EMAIL` if a watcher failed or stopped |

Emails go nowhere until `EMAIL_PROVIDER` is set to a real provider.

## Things to know

- **Limits** (checked 2027-01-01): Python functions may be up to 500 MB, and a request may run up to 5 minutes. Uploads are already capped at 4 MB, under Vercel's 4.5 MB request limit.
- **First search after a quiet spell is slower**: the search model (about 65 MB) downloads to the function's temporary folder when a new instance starts.
- **Still open before a public launch** (see PROGRESS.md): a named reviewer for rule changes (D9), attorney or DSO review (D7), the real-form accuracy test (P1.10), a paid Groq tier for more daily answers, and an email provider. Until then, consider turning on Vercel's **Deployment Protection** so only people you invite can open the site.
- **Library refresh** (`scripts.collect_sources` and `scripts.build_search_index`) still runs from your own computer, not on Vercel.
