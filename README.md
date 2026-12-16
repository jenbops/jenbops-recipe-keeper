# Recipe Keeper

A Jenbops application

A private, mobile-friendly web app for saving recipes, tagging them, and finding any of them fast. Built as a hands-on training project: design it like a product manager (requirements first), build it, containerize it, deploy it with Infrastructure as Code (IaC), and protect it.

- **Live:** `recipes.jenb-ops.dev` (private, behind a login), served from a Mac through a Cloudflare Tunnel since 2026-12-13
- **Requirements:** see the Product Requirements Document (PRD) in the project docs

## Features

- Add, edit, and delete recipes (title, ingredients, steps, notes, source link)
- Multiple tags per recipe, with tag-filter chips (a recipe must match all selected tags)
- Keyword search across title, ingredients, and steps (PostgreSQL full-text search)
- Search updates as you type, without a full page reload
- Import from link: paste a recipe page's address and the Add recipe form fills in for review; nothing is saved until you press Save. It reads the recipe data most sites publish (no AI service), and refuses private and local network addresses
- Recipe photos: an import keeps the page's photo, or makes an AI one (Cloudflare Workers AI, labeled as AI-generated) if there is none. On any recipe you can add your own screenshot or photo, or ask for an AI one. Photos are stored in the database, so backups include them
- **Make next** list, and a **Made** list of what you have cooked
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
Phone / tablet / laptop
      |
      v
Cloudflare  (Domain Name System (DNS), HTTPS, Access login wall)
      |
      |  Cloudflare Tunnel: the Mac connects OUT to Cloudflare, so no inbound ports are open
      v
Mac (OrbStack)
 +- Docker Compose
     +- cloudflared  (tunnel connector, `prod` profile)
     +- web          (FastAPI app)
     +- db           (PostgreSQL 17)
      |
      +--> nightly pg_dump --> ~/recipe-backups
```

There is one copy of the app and one database: what is added on a phone is saved on the Mac.

## Tech stack

| Layer | Choice |
|---|---|
| App | Python 3.14, FastAPI, Jinja2 templates, htmx |
| Database | PostgreSQL 17 (full-text search, many-to-many tags) |
| Look and feel | One shared stylesheet with theme variables (`app/static/`); from Google Fonts: Instrument Serif headings and DM Sans text in the Cookbook theme; Lora, Source Sans 3 and Nunito Sans in the other themes |
| Tests | pytest in Docker against a throwaway PostgreSQL database |
| Containers | Docker, Docker Compose (OrbStack) |
| Continuous integration | Google Cloud Build runs the tests until the Google Cloud project is deleted |
| Hosting | A Mac running OrbStack |
| Access and ingress | Cloudflare Tunnel and Cloudflare Access (one-time email code) |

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
├── .env.prod.example       # template for .env.prod (the tunnel token, live machine only)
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
│   ├── photos.py           # store and read recipe photos
│   ├── photo_ai.py         # make an AI photo with Cloudflare Workers AI
│   ├── add_photos.py       # command: add photos to recipes that have none
│   ├── recipe_parse.py     # read the recipe data from a web page (no network, no database)
│   ├── cleanup.py          # clean pasted text and match ingredients to steps (no database)
│   ├── convert.py          # command: dry run or apply the cleanup to recipes without steps
│   ├── themes.py           # the list of themes and the theme cookie
│   ├── db.py               # database connection
│   ├── static/             # app.css (shared styles), themes.css (theme colors), app.js (date, filters, errors)
│   └── templates/          # Jinja2 page templates
├── db/
│   ├── schema.sql          # full schema, used for new databases and tests
│   └── migrations/         # numbered, safe-to-rerun changes (001 to 008)
├── tests/                  # pytest tests
├── scripts/
│   ├── backup-local.sh         # Mac: nightly backup to ~/recipe-backups
│   ├── restore-local.sh        # Mac: safe restore test, or live restore
│   └── migrate.sh              # apply any migrations that have not run yet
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

The `db` and `web` services use `restart: unless-stopped`, so after a reboot the Docker engine (OrbStack, which starts at login) brings them back automatically. Containers you stopped yourself with `down` or `stop` stay stopped. The `cloudflared` service belongs to the `prod` profile: it starts only when asked for (see Hosting).

## Tests

```bash
docker compose run --rm --build test
```

`--build` rebuilds the image first so the tests always run your current code. Tests run inside Docker against a throwaway PostgreSQL database created from `db/schema.sql`, never against your real data.

## Database changes (migrations)

Schema changes are numbered files in `db/migrations/`, each written so it is safe to run twice, and mirrored in `db/schema.sql`. `./scripts/migrate.sh` applies the ones that have not run yet and records them in a `schema_migrations` table. Run it after pulling a change that adds a migration, before rebuilding `web`.

Migration 005 adds the `recipe_steps` table and the `ingredients.step_no` column for the grid view. It only adds; existing recipes are not rewritten.

Migration 006 adds `recipes.is_favorite` for saved recipes. Existing recipes start as not saved.

Migration 007 adds the `recipe_photos` table. Migration 008 adds `recipes.queued_at` and `recipes.made_at`.

## Your own photos

On the Add or Edit form, **Add a picture** takes a screenshot or photo from your device (large ones are shrunk before upload), and on a computer you can paste a screenshot. **Make an AI photo** appears when the Cloudflare AI settings are in `.env`. Nothing is kept until you press **Save**.

## Make next and Made

Each recipe has **Make next** and **I made this** buttons. **Make next** lists your picks in the order you chose them. **I made this** records the date, moves the recipe to **Made**, and takes it off **Make next**. These are separate from **Saved** (the heart). Existing recipes start on neither list.

## Adding photos to recipes that have none

This uses the source page's photo when the recipe has a link, and an AI photo otherwise. It never replaces a photo. It needs the two Cloudflare AI settings in `.env`.

```bash
./scripts/backup-local.sh
docker compose run --rm --build web python -m app.add_photos --dry-run   # list them, write nothing
docker compose run --rm --build web python -m app.add_photos --apply     # or --apply --id 12 13
```

If it stops because the daily free allowance is used up, run it again the next day. To redo an AI photo, open the recipe's Edit page, press **Try another AI photo**, and save.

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

## Updating the live app

The live site runs from its own checkout, `~/recipe-live/`, at a release tag. Your working folder (`~/repos/jenbops-recipe-keeper`) never serves the site: its `.env` sets `COMPOSE_PROJECT_NAME=recipe-dev` and other ports, so `docker compose` there cannot touch the live containers. The live Compose project is always named `jenbops-recipe-keeper`, because the database volume is `jenbops-recipe-keeper_pgdata`. Never rename it, and never run `docker compose down -v` on it.

1. Merge to `main` through a pull request, then tag it: `git tag -a vX.Y -m "..." && git push origin vX.Y`
2. Back up: `~/recipe-live/scripts/backup-local.sh` and note the recipe counts
3. `cd ~/recipe-live && git fetch --tags && git checkout vX.Y`
4. After a schema change: `./scripts/migrate.sh`
5. `./scripts/live-up.sh` (refuses to run unless on a clean release tag), then compare recipe counts, not just the HTTP status

Steps 2 to 5 are automated by `./scripts/deploy.sh vX.Y` (run from `~/recipe-live`). It refuses anything that is not a plain tag on `main`, records the counts, backs up and checks the backup can be read, checks out the tag, migrates, rebuilds, waits for `/health`, and compares the counts (they must not go down). If anything fails it goes back to the previous tag. A migration that already ran is not undone.

**Automatic deploys (GitHub Actions).** Pushing a `v*` tag starts `.github/workflows/deploy.yml`: the tests run on GitHub's servers, then the job runs `deploy.sh` on the self-hosted runner on the Mac. There is no separate approval step: the repository is private, so pushing the tag is the approval. `.github/workflows/ci.yml` runs the tests on every branch push, on GitHub's servers only. The Mac runner is kept narrow: it only ever runs the deploy job from a pushed tag, it never checks out or runs pull-request code, and the one third-party action is pinned to a full commit SHA. Runner setup: Settings, Actions, Runners, New self-hosted runner (macOS, ARM64), in a folder outside the repo (for example `~/actions-runner`), with `--labels recipe-live`, then `./svc.sh install && ./svc.sh start`. Do this only after the repository is private.

The backup, migrate and restore scripts always target the live project, wherever they are run from.

Known-good versions are marked with Git tags (`v1.0` and up). Never move or delete a released tag.

## The lab stack (for experiments and security scans)

Never point a scanner, a fuzzer or a risky experiment at the live site. A ZAP baseline scan once deleted every recipe on the live site, because its spider submits forms, including the delete buttons.

- `./scripts/lab-up.sh` starts project `lab` with its own database volume (`lab_pgdata`), its own generated password and ports 8101 (web) and 5533 (database). It holds none of the live secrets (no tunnel token, no AI token). It restores the newest backup from `~/Backups/recipe-keeper` into the lab and prints the counts. Run it again to reset the lab. Pass a backup file to use a specific one.
- Scan or break `http://127.0.0.1:8101` as much as you like. The live site is on port 8000 in another project.
- `./scripts/lab-down.sh` deletes the lab containers and volume (only the project named `lab`) after you type `lab`.
- Settings live in the git-ignored `.env.lab`, which `lab-up.sh` writes on first run.


## Hosting

- `.env.prod` (git-ignored, mode 600) holds `TUNNEL_TOKEN`, and only the `cloudflared` container reads it; `.env` has no tunnel token. Start the tunnel once with `docker compose --profile prod up -d cloudflared`; Docker restarts it after that.
- In Cloudflare, the tunnel's published application `recipes.jenb-ops.dev` points to `http://web:8000`, behind an Access application.
- The Mac must be on and awake: `sudo pmset -c sleep 0`, and OrbStack set to start at login.
- After a restart, someone has to log in (FileVault) before the site comes back.

## Continuous integration (Cloud Build)

`cloudbuild.yaml` runs the tests on every branch push, and the `main` ruleset requires that check. Both end when the Google Cloud project is deleted; remove the required check from the ruleset first.

## Data model

```
recipes ──< recipe_tags >── tags
recipes ──< ingredients
recipes ──  recipe_photos  (at most one each)
shopping_items  (standalone; remembers which recipes it came from)
```

- `recipes`: title, ingredients (the original text, kept untouched), steps, source_url, notes, servings, prep and cook minutes, a saved flag (`is_favorite`), when it was queued and last made (`queued_at`, `made_at`), timestamps, and a generated `search_vector` column indexed with a Generalized Inverted Index (GIN)
- `recipe_photos`: the picture itself, its type, and whether AI made it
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
| POST | `/r/{id}/mark` | Put on or take off Make next or Made |
| POST | `/r/new/import` | Fill the form from a web page |
| POST | `/r/new/photo`, `/r/new/photo/upload` | Make an AI photo, or take your own picture, for the form |
| GET | `/photo/{token}` | A stored photo |
| GET/POST | `/r/{id}/edit` | Edit a recipe |
| GET | `/r/{id}/delete` | Confirmation page: type `delete` to confirm |
| POST | `/r/{id}/delete` | Delete a recipe (refused with 400 unless `confirm=delete` is sent) |
| GET | `/r/{id}/ingredients` | Ingredient list scaled to a chosen number of servings |
| GET | `/shopping` | Shopping list |
| POST | `/shopping/add/{id}`, `/shopping/clear`, `/shopping/{item_id}/toggle`, `/shopping/{item_id}/delete` | Add a recipe's ingredients, clear the list, check off, remove an item |
| POST | `/theme` | Save the chosen theme in a cookie |
| GET/POST | `/recipes` | JSON list (`?q=` and repeated `?tag=`) / create |
| GET/PUT/DELETE | `/recipes/{id}` | JSON read / update / delete |
| GET | `/tags` | Tags with recipe counts |
| GET | `/health`, `/health/db` | Liveness checks |

## Backups and restore

A backup you have never restored is not proven: run the restore test after any change to the backup scripts.

`scripts/backup-local.sh` dumps the live Docker database to `~/recipe-backups/` (override with `BACKUP_DIR`), writes to a temporary file first, rejects suspiciously small dumps, and deletes backups older than 30 days (it always keeps the newest 5, so a long gap can never empty the folder). Docker (OrbStack) must be running.

It is scheduled with launchd, the macOS scheduler, through `~/Library/LaunchAgents/dev.jenbops.recipe-backup.plist` (kept outside the repo). The job runs daily at 21:00 local time, runs once after wake if the Mac was asleep, and writes its output to `~/recipe-backups/backup.log`.

`scripts/backup-offmac.sh` copies the backups to the external drive (`/Volumes/ESSD_MacbookProBackups/recipe-backups`; override with `OFFMAC_DIR`), then checks the newest copy with `gunzip -t` and a byte comparison. If the drive is not plugged in it says so and exits quietly. It never deletes anything on the drive. macOS must allow the job to write to the drive (Full Disk Access for the program launchd runs). Time Machine also copies `~/recipe-backups` when the drive is connected, but treat the plain copy as the one to restore from.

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

## Security

- No inbound ports: visitors reach the app only through the Cloudflare Tunnel; the app and database ports listen on this Mac only
- Cloudflare Access login in front of the whole site
- Cross-site request forgery (CSRF) defense: state-changing requests with a foreign `Origin` header are rejected
- Security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`)
- All database access uses parameterized queries (no string-built Structured Query Language (SQL))
- App container runs as a non-root user; dependency versions are pinned
- Secrets live only in the git-ignored `.env` and `.env.prod`; the tunnel token is in `.env.prod` alone, so the database, web and test containers never receive it

## Archived: Google Cloud hosting

Until 2026-12-13 the app ran on a Google Cloud VM, built with Terraform and configured with Ansible, with tag-triggered releases through Cloud Build. `infra/` and the `cloudbuild*.yaml` files are kept until the Google Cloud project is deleted and are no longer used. The Ansible playbook, the VM deploy timer and the cloud scripts were removed on 2026-12-15; they remain in git history before that date.

## Roadmap

Done: structured ingredients and sections, scaling, the recipe grid view, shopping list, themes and fonts, automated tests, tag-triggered releases, Python 3.14 and Terraform provider upgrades, VM configuration with Ansible, import from a web link, recipe photos, the Make next and Made lists, and the move from Google Cloud to a Mac.

Next:

- Self-host the htmx script and the fonts, pin their versions, and add a strict Content Security Policy
- Import from a PDF or a photo, with a review screen before saving
- The same pipeline in GitHub Actions
- Observability (OpenTelemetry and monitoring)
- Multi-user: each person owns their recipes
