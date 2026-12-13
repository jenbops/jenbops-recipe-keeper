# Recipe Keeper

A Jenbops application

A private, mobile-friendly web app for saving recipes, tagging them, and finding any of them fast. Built as a hands-on training project: design it like a product manager (requirements first), build it, containerize it, deploy it with Infrastructure as Code (IaC), and protect it.

- **Live:** `recipes.jenb-ops.dev` (private, behind a login)
- **Requirements:** see the Product Requirements Document (PRD) in the project docs

## Features

- Add, edit, and delete recipes (title, ingredients, steps, notes, source link)
- Multiple tags per recipe, with tag-filter chips (a recipe must match all selected tags)
- Keyword search across title, ingredients, and steps (PostgreSQL full-text search)
- Search updates as you type, without a full page reload
- Import from link: paste a recipe page's address and the Add recipe form fills in for review; nothing is saved until you press Save. It reads the recipe data most sites publish (no AI service), refuses private and local network addresses, and stores no photos
- Servings, prep time, and cook time on each recipe
- Structured ingredients (quantity, unit, name, note), including section labels such as `crust:` and `filling:` that group the list on the recipe page
- Scale a recipe up or down by servings
- Optional grid view: enter steps separately, pick the step each ingredient joins, and the recipe page adds a compact grid at the top: ingredients down the left, one column per step headed by a single action ("melt", "mix", "fold in", "bake 350°F 30 to 40 min"), with preheat and pan-prep lines above it (a stacked list on phones). The ingredient list and the full steps stay below as before; recipes without separate steps look the same as before
- Pasted-recipe cleanup tool: removes web junk (bullets, emojis, hashtags, captions) and proposes grid steps, with a dry run to review first
- Shopping list built from recipes: combines matching ingredients, with an "I already have this" checkoff
- Three color themes (Cookbook, the default; Navy and Gold; Pearl), saved in a cookie
- Cookbook-style home screen: a featured recipe (the most recently updated), tag filters, recipe cards, a sidebar on larger screens and bottom navigation on phones
- Save recipes with the heart button and find them in the Saved view
- Mobile-first layout with large tap targets and visible keyboard focus
- A JavaScript Object Notation (JSON) interface with interactive docs at `/docs`

## Architecture

```
Phone / laptop
      |
      v
Cloudflare  (Domain Name System (DNS), HTTPS, Access login wall)
      |
      |  Cloudflare Tunnel: the VM connects OUT to Cloudflare, so no inbound ports are open
      v
Google Cloud e2-micro Virtual Machine (VM), Debian 12
 +- Docker Compose
     +- cloudflared  (tunnel connector)
     +- web          (FastAPI app)
     +- db           (PostgreSQL 17)
      |
      +--> nightly pg_dump --> private Cloud Storage bucket (30-day auto-delete)
```

## Tech stack

| Layer | Choice |
|---|---|
| App | Python 3.14, FastAPI, Jinja2 templates, htmx |
| Database | PostgreSQL 17 (full-text search, many-to-many tags) |
| Look and feel | One shared stylesheet with theme variables (`app/static/`); from Google Fonts: Instrument Serif headings and DM Sans text in the Cookbook theme; Lora, Source Sans 3 and Nunito Sans in the other themes |
| Tests | pytest in Docker against a throwaway PostgreSQL database |
| Containers | Docker, Docker Compose (OrbStack locally) |
| Continuous integration and delivery | Google Cloud Build runs the tests; a tag push publishes an approved release that the VM deploys by itself |
| Hosting | Google Cloud Platform (GCP) e2-micro VM, Always Free eligible |
| Infrastructure as Code | Terraform with the Google provider 8.x (network, firewall, VM, service account, backup bucket) |
| VM configuration | Ansible, run from the Mac through the Identity-Aware Proxy tunnel (tmux, Docker service, deploy timer, nightly backup job) |
| Access and ingress | Cloudflare Tunnel and Cloudflare Access (one-time email code) |
| Admin access | Secure Shell (SSH) through Identity-Aware Proxy (IAP), no public SSH |

## Project structure

```
.
├── compose.yaml            # db, web, and cloudflared (prod profile) services
├── Dockerfile              # app image, runs as a non-root user
├── cloudbuild.yaml         # Cloud Build: run the tests on every push
├── cloudbuild-release.yaml # Cloud Build: run the tests, then approve a tagged release
├── pytest.ini              # test settings
├── requirements.txt        # pinned dependency versions
├── requirements-dev.txt    # test-only dependencies
├── .env.example            # template for the local, git-ignored .env
├── app/
│   ├── main.py             # JSON endpoints, security middleware
│   ├── ui.py               # HTML pages (list, view, add, edit, delete, theme picker)
│   ├── shopping_ui.py      # shopping list pages
│   ├── repo.py             # recipe database queries
│   ├── shopping_repo.py    # shopping list database queries
│   ├── ingredients.py      # ingredient line parser and section labels
│   ├── scaling.py          # scale ingredients by servings
│   ├── grid.py             # grid view: which ingredient rows each step covers
│   ├── backfill.py         # fill ingredient rows for older recipes
│   ├── page_fetch.py       # download a page for import, blocking private network addresses
│   ├── recipe_parse.py     # read the recipe data from a web page (no network, no database)
│   ├── cleanup.py          # clean pasted text and match ingredients to steps (no database)
│   ├── convert.py          # command: dry run or apply the cleanup to recipes without steps
│   ├── themes.py           # the list of themes and the theme cookie
│   ├── db.py               # database connection
│   ├── static/             # app.css (shared styles), themes.css (theme colors), app.js (date, filters, errors)
│   └── templates/          # Jinja2 page templates
├── db/
│   ├── schema.sql          # full schema, used for new databases and tests
│   └── migrations/         # numbered, safe-to-rerun changes (001 to 006)
├── tests/                  # pytest tests
├── deploy/                 # systemd service and timer for the VM's release watcher
├── ansible/
│   ├── site.yaml               # the playbook: what the VM should look like
│   └── inventory.example.yaml  # template; copy to inventory.yaml (git-ignored) and fill in
├── scripts/
│   ├── backup.sh               # cloud VM: nightly backup to Cloud Storage
│   ├── backup-local.sh         # Mac: nightly backup to ~/Backups/recipe-keeper
│   ├── restore-local.sh        # Mac: safe restore test, or live restore
│   ├── push-local-to-cloud.sh  # Mac: replace the cloud database with the local one
│   ├── migrate.sh              # apply any migrations that have not run yet
│   ├── deploy-watch.sh         # VM: check for a newly approved release
│   └── deploy.sh               # VM: back up, check out the tag, migrate, rebuild, health check
└── infra/                  # Terraform
    ├── main.tf  variables.tf  outputs.tf
    └── startup.sh          # creates a 2 GB swap file on first boot
```

## Run locally

Prerequisites: Docker (or OrbStack) running.

```bash
cp .env.example .env            # then edit the password
docker compose up -d --build    # build and start db + web
docker compose exec -T db psql -U recipes -d recipes < db/schema.sql
open http://localhost:8000      # the app
open http://localhost:8000/docs # interactive JSON docs
```

Stop with `docker compose down` (keeps data) or `docker compose down -v` (also deletes the database volume).

The `db` and `web` services use `restart: unless-stopped`, so after a reboot the Docker engine (OrbStack, which starts at login) brings them back automatically. Containers you stopped yourself with `down` or `stop` stay stopped. The `cloudflared` service belongs to the `prod` profile and never starts locally.

## Tests

```bash
docker compose run --rm --build test
```

`--build` rebuilds the image first so the tests always run your current code. Tests run inside Docker against a throwaway PostgreSQL database created from `db/schema.sql`, never against your real data.

## Database changes (migrations)

Schema changes are numbered files in `db/migrations/`, each written so it is safe to run twice, and mirrored in `db/schema.sql`. `./scripts/migrate.sh` applies the ones that have not run yet and records them in a `schema_migrations` table. The VM runs it automatically on every deploy.

Migration 005 adds the `recipe_steps` table and the `ingredients.step_no` column for the grid view. It only adds; existing recipes are not rewritten.

Migration 006 adds `recipes.is_favorite` for saved recipes. Existing recipes start as not saved.

## Cleaning up pasted recipes

Recipes copied from the web often bring bullets, emojis, markdown symbols, hashtags and captions with them. This tool cleans those recipes and adds the grid steps. It only looks at recipes that have no separate steps yet, so running it twice changes nothing.

1. Back up first: `./scripts/backup-local.sh`
2. Review the dry run, which writes nothing:

   ```bash
   docker compose run --rm --build web python -m app.convert --dry-run             # all unconverted recipes
   docker compose run --rm --build web python -m app.convert --dry-run --original --id 12
   ```

3. Apply only the recipes you checked, by their id (the number at the end of the recipe's web address):

   ```bash
   docker compose run --rm --build web python -m app.convert --apply --id 12 13
   ```

By default the stored ingredients and steps text is left as it was; only the ingredient rows and grid steps are written. Saving that recipe on the Edit page rebuilds the rows from the stored text, so add `--replace-text` to store the cleaned text too. That overwrites the original, which then exists only in your backups.

The matching is a best guess from shared words. Check each recipe afterward and fix any ingredient with the step pickers on the Edit page. A dry run marked `INCOMPLETE` means the steps stop mid-sentence or on a heading, usually from a cut-off paste.

## Releases and deployment

Known-good versions are marked with Git tags (`v1.0` and up). The release flow is:

1. Merge to `main` through a pull request. Cloud Build runs the tests on every push and must pass.
2. Confirm `main` has what you expect, then tag it: `git tag -a v1.7 -m "message" && git push origin v1.7`.
3. The tag starts a Cloud Build trigger that runs the tests again and, if they pass, writes the tag name to a private releases bucket.
4. A systemd timer on the VM checks that bucket every 5 minutes. When it sees a new tag, `scripts/deploy.sh` backs up the database, checks out the tag, runs migrations, rebuilds, health-checks, and rolls back if the check fails.

The VM only has read access to the releases bucket and no inbound access, so nothing from outside can push code to it. Never move or delete a released tag: the VM decides whether a release is already deployed by its tag name. A release ships code and migrations, not recipes; use `scripts/push-local-to-cloud.sh` to copy data.

To return to a known-good version locally: `git checkout v1.0`.

## Continuous integration (Cloud Build)

`cloudbuild.yaml` starts a throwaway PostgreSQL container, builds the test image (the `test` stage of the Dockerfile), and runs the tests against it. A trigger runs it on every branch push. `cloudbuild-release.yaml` does the same for tag pushes, then publishes the approved tag. Setup needs: the Cloud Build service enabled, a build service account with only the roles it needs (Logs Writer for tests; write access to the single releases bucket for the release trigger), and the Cloud Build GitHub app granted access to this repository. The release trigger must name `cloudbuild-release.yaml` explicitly; "Autodetected" would pick `cloudbuild.yaml` instead.

## Data model

```
recipes ──< recipe_tags >── tags
recipes ──< ingredients
shopping_items  (standalone; remembers which recipes it came from)
```

- `recipes`: title, ingredients (the original text, kept untouched), steps, source_url, notes, servings, prep and cook minutes, a saved flag (`is_favorite`), timestamps, and a generated `search_vector` column indexed with a Generalized Inverted Index (GIN)
- `tags`: unique, lowercased names
- `recipe_tags`: join table; deleting a recipe removes its links
- `ingredients`: one row per ingredient line, with position, quantity, unit, name, note, the original text, and an optional section label (`Crust`, `Filling`); rebuilt from the recipe text on every save; `step_no` is the step the ingredient joins in the grid view
- `recipe_steps`: optional separate steps for the grid view (position, text, prep flag); deleting a recipe removes them. The free-text `steps` column stays as it is and still feeds search
- `shopping_items`: one shared list, unique on lowercased name plus unit, with an "I already have this" flag and the recipes it came from

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Web app: list, search, tag filter |
| GET/POST | `/r/new` | Add a recipe |
| GET | `/r/{id}` | View a recipe |
| POST | `/r/{id}/favorite` | Save or unsave a recipe |
| GET/POST | `/r/{id}/edit` | Edit a recipe |
| POST | `/r/{id}/delete` | Delete a recipe |
| GET | `/r/{id}/ingredients` | Ingredient list scaled to a chosen number of servings |
| GET | `/shopping` | Shopping list |
| POST | `/shopping/add/{id}`, `/shopping/clear`, `/shopping/{item_id}/toggle`, `/shopping/{item_id}/delete` | Add a recipe's ingredients, clear the list, check off, remove an item |
| POST | `/theme` | Save the chosen theme in a cookie |
| GET/POST | `/recipes` | JSON list (`?q=` and repeated `?tag=`) / create |
| GET/PUT/DELETE | `/recipes/{id}` | JSON read / update / delete |
| GET | `/tags` | Tags with recipe counts |
| GET | `/health`, `/health/db` | Liveness checks |

## Deploy

Prerequisites: a GCP project with billing enabled and a budget alert, `gcloud` signed in, Terraform, and a domain on Cloudflare.

1. **Provision:** `cd infra && terraform init && terraform plan && terraform apply`
2. **Connect:** `gcloud compute ssh recipe-keeper --zone us-central1-a --tunnel-through-iap`
3. **On the VM:** install Docker, add a read-only GitHub deploy key, clone the repo, create `.env` (strong random database password, `TUNNEL_TOKEN`, `COMPOSE_PROFILES=prod`).
4. **Start:** `docker compose up -d --build`, then apply `db/schema.sql`.
5. **Cloudflare:** create an Access application with an Allow policy for your email, create a tunnel, and add a published route to `http://web:8000`.
6. **Configure the VM:** run the Ansible playbook (next section) to install the release watcher timer and the nightly backup job.

## Configuring the VM (Ansible)

`ansible/site.yaml` describes what the VM should look like, and running it brings the VM to that state. It is safe to run repeatedly: when the VM already matches, nothing changes.

It manages:

- `tmux` installed
- the Docker service enabled and running, and the deploy user in the `docker` group
- the release watcher units (`deploy/recipe-deploy.service` and `.timer`) copied from this repo into `/etc/systemd/system`, and the timer enabled
- the nightly database backup in the deploy user's crontab (03:15)

It does **not** manage secrets (`.env`, the GitHub deploy key, the Cloudflare tunnel token), the Docker installation itself, or anything inside the containers or database.

Prerequisites: Ansible on the Mac (`brew install ansible`), `gcloud` signed in, and the SSH key that `gcloud compute ssh` creates (`~/.ssh/google_compute_engine`).

One-time setup:

```bash
cp ansible/inventory.example.yaml ansible/inventory.yaml
```

Edit `ansible/inventory.yaml` and replace `YOUR_VM_USER` (twice) and `YOUR_PROJECT_ID`. This file is git-ignored on purpose, so your real values never reach GitHub. If `vm_user` holds the wrong text, a run can try to create a user with that name, so check it with:

```bash
ansible -i ansible/inventory.yaml all -m debug -a "var=vm_user"
```

Every run starts with check mode, which shows what would change without changing anything:

```bash
ansible -i ansible/inventory.yaml all -m ping                                   # test the connection (expect "pong")
ansible-playbook -i ansible/inventory.yaml ansible/site.yaml --check --diff     # preview
ansible-playbook -i ansible/inventory.yaml ansible/site.yaml                    # apply
```

A matching VM shows `changed=0` in the recap. Anything else is a difference between the VM and this repo; read the diff before applying.

Notes:

- Ansible runs from the Mac through the Identity-Aware Proxy tunnel, so the VM needs no public SSH and no extra software; Debian's Python is enough.
- Ansible identifies its cron entry by the `#Ansible:` comment above it. Do not hand-edit that line in `crontab -e`, and do not keep a second hand-written copy of the same job, or you will get two backups.
- No release tag is needed for Ansible changes: the VM's deploys use only the application code.

## Backups and restore

Recipes live in two places (the local Mac stack and the cloud VM), so each has its own backup. A backup you have never restored is not proven: run the restore test after any change to the backup scripts.

### Cloud (VM)

`scripts/backup.sh` dumps the database, compresses it, and uploads it to a private bucket. A cron entry runs it nightly (03:15 Coordinated Universal Time (UTC)). Old backups are deleted by a 30-day bucket rule.

Restore test (use a throwaway database, never the live one):

```bash
gcloud storage cp gs://<bucket>/db/<backup>.sql.gz /tmp/restore.sql.gz
docker compose exec -T db psql -U recipes -d postgres -c "CREATE DATABASE restore_test;"
gunzip -c /tmp/restore.sql.gz | docker compose exec -T db psql -U recipes -d restore_test
docker compose exec -T db psql -U recipes -d restore_test -c "SELECT title FROM recipes;"
docker compose exec -T db psql -U recipes -d postgres -c "DROP DATABASE restore_test;"
```

### Local (Mac)

`scripts/backup-local.sh` dumps the local Docker database to `~/Backups/recipe-keeper/`, writes to a temporary file first, rejects suspiciously small dumps, and keeps the newest 14 backups. Docker (OrbStack) must be running.

It is scheduled with launchd, the macOS scheduler, through `~/Library/LaunchAgents/dev.jenbops.recipe-backup.plist` (kept outside the repo). The job runs daily at 21:00 local time, runs once after wake if the Mac was asleep, and writes its output to `~/Backups/recipe-keeper/backup.log`.

| Command | Purpose |
|---|---|
| `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.jenbops.recipe-backup.plist` | load the job (once; it also loads at login) |
| `launchctl kickstart -k gui/$(id -u)/dev.jenbops.recipe-backup` | run it now |
| `launchctl print gui/$(id -u)/dev.jenbops.recipe-backup` | show state and last exit code (0 means success) |
| `launchctl bootout gui/$(id -u)/dev.jenbops.recipe-backup` | unload it (also do this before editing the plist, then bootstrap again) |

### Restoring locally

```bash
./scripts/restore-local.sh                  # SAFE TEST: newest backup into a throwaway database, prints counts and titles, then deletes it
./scripts/restore-local.sh FILE.sql.gz      # same, for a specific backup
./scripts/restore-local.sh [FILE] --live    # REPLACES the real local database
```

`--live` asks you to type `RESTORE`, takes a safety backup of the current data first, stops the web container, drops and recreates the database, loads the backup as one all-or-nothing transaction, and restarts the web container. Because the safety backup becomes the newest file, name the file you want explicitly after a live restore.

### Pushing local data to the cloud

```bash
./scripts/push-local-to-cloud.sh
```

Takes a fresh local dump, shows recipe and tag counts for local and cloud, asks you to type `PUSH`, uploads the dump over the Identity-Aware Proxy tunnel, takes a safety backup of the cloud database to the bucket, then replaces the cloud database and restarts the cloud web container. Settings can be overridden with `PROJECT_ID`, `ZONE`, and `VM`.

Before using it:

- Recipes that exist only in the cloud are replaced (they remain in the safety backup for 30 days).
- The cloud site is briefly unavailable while the web container is stopped.
- The cloud code version must match the local database structure; deploy the matching code first after any schema change.
- To see the counts without changing anything, run it and type anything other than `PUSH`.

## Security

- No inbound ports: visitors reach the app only through the Cloudflare Tunnel; SSH is allowed only from Google's IAP range
- Cloudflare Access login in front of the whole site
- Cross-site request forgery (CSRF) defense: state-changing requests with a foreign `Origin` header are rejected
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`)
- All database access uses parameterized queries (no string-built Structured Query Language (SQL))
- App container runs as a non-root user; dependency versions are pinned
- Secrets live only in the git-ignored `.env` on each machine; the GitHub deploy key is read-only
- Automatic Debian security updates on the VM

## Measured footprint

On the 1 GB VM with a 2 GB swap file: the web container uses about 52 MiB and PostgreSQL about 40 MiB at idle.

## Cost notes

Designed to stay within GCP Always Free limits: one e2-micro VM in `us-west1`, `us-central1`, or `us-east1`, a 30 GB standard disk, and under 1 GB of outbound traffic. The VM's temporary external IP address could in theory be billed (about $3.65 per month in the worst case); no external IP charge has appeared in the billing reports so far, but billing data lags, so keep re-checking. Keep a budget alert set, and remember that leftover resources from other projects (such as a Cloud DNS zone) can bill the same account.

## Tear down

```bash
cd infra && terraform destroy
```

The backup bucket has `force_destroy = false`, so Terraform refuses to delete it while it holds backups. Set it to `true` first if you really want everything gone. Also delete the Cloudflare tunnel and Access application.

## Roadmap

Done: structured ingredients and sections, scaling, the recipe grid view, shopping list, themes and fonts, automated tests, tag-triggered releases, Python 3.14 and Terraform provider upgrades, and VM configuration with Ansible.

Next:

- Self-host the htmx script and the fonts, pin their versions, and add a strict Content Security Policy
- Import from a web page address, a PDF, or a photo, with a review screen before saving
- The same pipeline in GitHub Actions
- Observability (OpenTelemetry and monitoring)
- Multi-user: each person owns their recipes
- Remote Terraform state
