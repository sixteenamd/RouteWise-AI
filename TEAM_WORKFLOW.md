# RouteWise AI team workflow

## Get access

Accept the invitation to the private `sixteenamd/RouteWise-AI` repository with your GitHub account. In Codex, connect that account, select a Cloud environment, and open the existing repository. If the connection cannot see the repository after you accept the invitation, check that the GitHub connection grants access to it. The owner can see accepted access and pending invitations in [repository access settings](https://github.com/sixteenamd/RouteWise-AI/settings/access).

App-only testers can use an invited Streamlit viewer account once the app is deployed. GitHub access is for teammates who contribute code. Streamlit also recognizes GitHub contributors with push or admin access as app developers.

## Make and review a change

Start each independent task from the latest remote `main` in a clean Cloud checkout. Use a unique feature branch such as `maya/carrier-data-contract`. Coordinate branch names and file ownership in a GitHub issue or draft pull request.

```bash
git fetch origin main
git switch -c maya/carrier-data-contract origin/main
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

After making changes, run the tests again. For UI changes, also run `python -m streamlit run app.py` in Cloud and exercise the affected pages. Review `git diff`, stage only the files for your task, and commit and push the branch.

```bash
git add <files-you-changed>
git commit -m "Describe the change"
git push -u origin HEAD
```

Open a pull request against `main` through GitHub or the connected Codex integration. Include what changed, how you tested it, and any shared interfaces you changed. Ask a teammate to review it.

The **Tests** workflow runs on new, updated, and reopened pull requests, and when a draft is marked ready for review. Wait for both **pytest (Python 3.10)** and **pytest (Python 3.12)** to succeed in the pull request's checks section. Open **Details** on a check to read its logs, or use the repository's **Actions** tab. If a check fails, fix the issue on your feature branch and push again. GitHub will start fresh checks.

## Coordinate overlapping work

- Keep one task per feature branch. Use separate branches or Cloud checkouts when working in parallel. Avoid direct pushes to `main` and force-pushes to shared branches.
- Agree on interfaces before changing shared files such as `app.py`, `src/state.py`, or `requirements.txt`. Share expected inputs and outputs in the issue or PR so teammates can build against the same contract.
- Before final review, run `git fetch origin main` and `git merge origin/main` on your feature branch. Resolve conflicts with the author of the overlapping change, rerun tests, and push the result.
- If the GitHub plan supports protection for private branches, the owner can require a pull request, one approval, and both pytest checks on `main`. Keep force pushes and deletions disabled. Until protection is enabled, follow the same review process as a team. [GitHub branch protection documentation](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)

## Suggested ownership for future phases

| Workstream | Responsibility |
| --- | --- |
| Carrier API integration and data collection | Own carrier adapters, rate and transit data collection, and the normalized quote format. |
| Machine learning cost prediction | Own training data preparation, baseline models, evaluation, and the prediction interface. |
| Shipping optimization and recommendations | Own ranking logic, the cost and speed trade-offs, and tests for each shipping priority. |
| Streamlit interface and AI integration | Own navigation and forms, presentation of quotes and predictions, and integration of recommendation explanations when those services are ready. |

Agree on shipment fields, units, quote and prediction formats, and failure behavior before implementing integrations. Keep credentials in service or environment secret settings and use synthetic shipment examples in shared tests.

## Deploy a private browser preview

1. The repository owner signs into [Streamlit Community Cloud](https://share.streamlit.io/) and connects their GitHub account. In the workspace settings, open **Linked accounts** and authorize access to private repositories. Deployment requires GitHub admin access. Review the OAuth scope before accepting it. [Streamlit GitHub setup](https://docs.streamlit.io/deploy/streamlit-community-cloud/get-started/connect-your-github-account)
2. Choose **Create app**, then deploy from the existing GitHub repository. Use repository `sixteenamd/RouteWise-AI`, branch `main`, and entry point `app.py`. Choose Python 3.12 in **Advanced settings** to match the verified Cloud runtime. The root `requirements.txt` supplies Streamlit. No secrets are needed for offline guidance. Only the owner should configure [optional online assistance](API_SETUP.md) after verifying viewer access. [Streamlit deployment instructions](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
3. Apps deployed from private repositories start private. In the deployed app's **Settings → Sharing**, confirm **Only specific people can view this app**. Invite classmates who need viewer access by email. GitHub developers with push or admin rights already have access through their developer permissions. Community Cloud currently allows one private app at a time. [Streamlit sharing documentation](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app)
4. Copy the generated app URL after deployment succeeds. Open it in a signed-out browser to verify that it requires authentication, then have an invited teammate sign in, submit the default shipment, and verify the comparison on Delivery Dashboard. Share the verified URL with the team after those checks.
