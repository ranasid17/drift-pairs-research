# Drift agent workflow

- Keep work within the currently authorized data-foundation scope. No statistical
  models, signals, portfolios or backtesting unless separately requested.
- Open PRs with `python scripts/github_app.py gh pr create ...` so the GitHub App
  is the PR author and ranasid17 can formally approve. Request ranasid17 as reviewer
  and link the relevant issue in Development (`Closes #N` for the completion PR).
- Read docs/GITHUB_APP.md for setup and operational boundaries. If the bot has not
  been configured or authentication fails, report that limitation; do not silently
  fall back to creating the PR under ranasid17's identity. Do not approve or merge
  as the bot. Use the app's verified-commit workflow on feature branches; retain
  the existing signed git push setup and technical merge gates.
- Keep app keys/configuration outside the repository. Never print/persist tokens
  or paste private keys into comments/chat. Use the owner CLI only for project-board
  and authorized administrative operations unsupported by the scoped app.
- Track bounded work in repository issues and Project 3 with owner, priority,
  milestone and accurate status. Record checks and material limitations before
  asking for review; attach each created PR to the current Codex chat.
