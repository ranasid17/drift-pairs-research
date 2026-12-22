# Rename runbook · #148–150

The owner coordinates the switch after #171 and the compatibility changes land. Keep the current default until then. Pause publication and reconcile or land open stacks first. No second repository, push override or automatic redirects.

| Surface | During transition |
|---|---|
| Repository and GitHub App | ranasid17/drift-pairs-research → ranasid17/openmarketkit, numeric ID 1473827916. The rana-codex-agent installation selects this repo. Keep its ID/key in external configuration. ranasid17/drift-quant is a historical configuration alias only. |
| Automation | Update local remotes, integration links, dependency submission detector (uses GITHUB_REPOSITORY), README badges and release URLs. Check [Project 3](https://github.com/users/ranasid17/projects/3), milestones, issues and base branches. |
| Display | Rename web title, header, connection help, packaging names, launcher text and setup instructions. Preserve old tag names, hashes, issue references and historical records. |
| Runtime | Keep drift-data, drift_data, POLYGON_API_KEY, DRIFT_WEB_PORT, database downloads/v1/jobs/jobs.sqlite3, cookies, browser event/storage names and export filenames. Keep drift-web image namespace, drift-web.tar, project drift-web and drift-web_downloads. |
| Evidence | Keep schema versions, source fingerprints, immutable manifests and original IDs. Never rewrite historical acceptance records to force compatibility. Follow [backup procedure](OMK_BASELINE.md). |

## Owner checklist

1. Capture main revision and rules. At baseline main blocks deletion and force pushes, requires signatures, one approval, stale review dismissal, resolved threads, strict offline CI and CodeQL (errors / high security). Confirm each after the switch. Preserve local signed pushes.
2. Rename the existing repo in Settings. Update the checkout using `git remote set-url origin git@github.com:ranasid17/openmarketkit.git`. Run `export OMK_GITHUB_REPOSITORY=ranasid17/openmarketkit` then `python scripts/github_app.py status`. Both the returned repo ID and full name must match. Do not print private config.
3. With that environment, publish the default-path and active-link patch through the existing [app workflow](GITHUB_APP.md). Use the new name as default, retaining both target names and the legacy config alias. Inspect the verified commit, bot authorship and assigned reviewer on a small docs PR linked to #150. Check signed CI, Projects, releases and issue links. Unset the override after the default lands and repeat status in a fresh shell.
4. On binding failure stop publication. The owner checks the selected installation and identity, restores the prior GitHub name if necessary, restores remotes and default, and rechecks status and rules. Never substitute owner-authored PRs. Record evidence on #150 before resuming.
