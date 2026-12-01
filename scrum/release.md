# Release runbook (`writeskew`)

Owner: Pawan (`S5-B-03`, `S5-B-04`) · Release sign-off: Rafi (`S5-D-03`).

Everything here uses GitHub Actions OIDC Trusted Publishing (`.github/workflows/release.yml`). No PyPI API tokens or long-lived secrets exist in repository settings.

---

## 1. Go / No-Go checklist (filled by Rafi at freeze, `S5-D-03`)

| Check | Requirement | Owner | Status |
|---|---|---|---|
| CI green | All `ci.yml` jobs green on `main` (`ea62351`, run `46716090983`: 7/7 jobs `success`) | Pawan | [x] |
| Held-out results published | `racebench/results/2026-11-30-heldout.md` merged with frozen SHA `ef3eb79` | Pawan | [x] |
| Zero clean false alarms | 0 Reproduced findings on 4 held-out and 3 public clean RaceBench twins | Pawan | [x] |
| Clean install < 5 min | `install check (clean machine)` passes under 300s (`success` in `46716090983`) | Pawan | [x] |
| Docs site build | `uv run --group docs mkdocs build --strict` exits 0 (`success` in `46716090983`) | Javeria | [x] |
| README final | Final numbers, 30s recording, install steps merged (pending README indentation fix PR `#223`) | Rafi / Javeria | [ ] |
| Landing page live | Site deployed from `main` (blocked: `writeskew/writeskew` is private; `gh api repos/writeskew/writeskew/pages` returns `404` until repo is public and Pages Source is set to GitHub Actions) | Javeria | [ ] |
| No release blockers | Open v0.1 blockers closed or deferred to v0.2 (`#200`–`#204` to move to a `v0.2` milestone; Sprint 5 tasks `#81`, `#85`, `#87`, `#89`, `#152` remaining) | Rafi | [ ] |
| Tag protection active | Only `Mustaqeem-Rafi` and `Pawanrudupa` can push `v*` tags (`scrum/github-setup.md` §4.1; blocked: `rulesets` API returns HTTP `403` while repo is private on free plan) | Rafi / Pawan | [ ] |

**Decision:** **NO-GO** as of 2026-12-02 (conditional — ready to flip to **GO** at Thursday 3 December 18:00 IST code freeze once: (1) README indentation fix PR `#223` merges, (2) `writeskew/writeskew` is made public so GitHub Pages and `v*` tag protection rulesets enable, (3) open triage issues `#200`–`#204` are moved to a `v0.2` milestone, and (4) Thursday's clean-machine demo integration run passes).

---

## 2. Rehearsal on TestPyPI (`v0.1.0rc2`)

Run after code freeze and after `.github/workflows/release.yml` changes are merged into `main`:

1. Ensure `main` is clean and up to date:
   ```bash
   git switch main && git pull --ff-only
   ```
2. Create and push the release-candidate tag (contains `rc`, so `release.yml` routes to **`publish-testpypi`**):
   ```bash
   git tag -a v0.1.0rc2 -m "Release candidate 0.1.0rc2"
   git push origin v0.1.0rc2
   ```
3. Watch **Actions → release** for tag `v0.1.0rc2`:
   - `build` builds `.whl` and `.tar.gz`, sets version `0.1.0rc2` in `pyproject.toml` and `src/writeskew/__init__.py`, attaches build provenance via `actions/attest-build-provenance@v2`, and computes `SHA256SUMS.txt`.
   - `publish-testpypi` uploads to TestPyPI via OIDC and creates a GitHub pre-release with `dist/*`, `SHA256SUMS.txt`, and SHA-256 hashes in the release notes.
4. Verify clean install from TestPyPI using `pipx`:
   ```bash
   pipx install --index-url https://test.pypi.org/simple/ --pip-args="--extra-index-url https://pypi.org/simple" writeskew==0.1.0rc2
   writeskew --version
   writeskew doctor racebench/apps/bookshop/planted
   ```
5. Verify artifact attestation and SHA-256 checksums from the GitHub release:
   ```bash
   gh release download v0.1.0rc2 --dir /tmp/ws-rc2
   (cd /tmp/ws-rc2 && sha256sum -c SHA256SUMS.txt)
   gh attestation verify /tmp/ws-rc2/writeskew-0.1.0rc2-py3-none-any.whl --owner writeskew
   ```

---

## 3. Production release to PyPI (`v0.1.0`)

Only after the Go/No-Go checklist (§1) is signed off as **GO** (`S5-D-03`) and the `rc2` rehearsal (§2) passed:

1. Verify `pyproject.toml`, `src/writeskew/__init__.py`, and `CHANGELOG.md` are merged on `main` with version `0.1.0` and section `## [0.1.0] — 2026-12-04`.
2. Verify **Settings → Environments → `pypi`** has the `pypi` trusted publisher active (and reviewer approval configured if enabled).
3. Tag `main` with `v0.1.0` (does **not** contain `rc`, so `release.yml` routes to **`publish-pypi`**) and push:
   ```bash
   git switch main && git pull --ff-only
   git tag -a v0.1.0 -m "writeskew v0.1.0"
   git push origin v0.1.0
   ```
4. Monitor **Actions → release**:
   - `build` builds signed/attested artifacts and `SHA256SUMS.txt`.
   - `publish-pypi` mints an OIDC token, publishes `writeskew==0.1.0` + PEP 740 attestations to production PyPI, and creates the `v0.1.0` GitHub Release with `dist/*`, `SHA256SUMS.txt`, SHA-256 checksums, attestation verification instructions, and auto-generated notes.
5. Verify production installation on a clean machine (no repo checkout needed):
   ```bash
   pipx install writeskew==0.1.0
   writeskew --version
   writeskew --help
   ```
6. Verify provenance and hashes on the downloaded wheel:
   ```bash
   gh release download v0.1.0 --dir /tmp/ws-010
   (cd /tmp/ws-010 && sha256sum -c SHA256SUMS.txt)
   gh attestation verify /tmp/ws-010/writeskew-0.1.0-py3-none-any.whl --owner writeskew
   ```

---

## 4. Rollback / hotfix policy

- PyPI releases are immutable (`0.1.0` cannot be overwritten or re-uploaded).
- If a critical packaging or runtime regression is discovered after `v0.1.0` publishes:
  1. Immediately **yank** the affected version on PyPI (**Project → Manage → Releases → `0.1.0` → Options → Yank**).
  2. Land the targeted fix on `main`, bump version to `0.1.1`, and push tag `v0.1.1` using §3.
