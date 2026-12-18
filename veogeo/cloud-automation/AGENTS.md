# Cloud delivery instructions

- Read README.md and environment.lock.json before changing release inputs.
- Work through PRs targeting cn-vg in the three VeoGeo repositories.
- Use GitHub Actions for builds and deployment. Do not run Compose or Cloud Build.
- Preserve upstream source and user changes. Put product changes in maintained
  overlays and ordered patches. Check materialized source and source cleanliness.
- Change the MapStore commit, wheel checksum and Dockerfile together. Pin
  GeoServer Cloud tags and verify their Actions provenance before promotion.
- Never print or commit credentials, environment files, Terraform state or tokens.
- Keep issues updated with problem, solution, source versions, CI, deployment
  and runtime evidence. Leave open until the user confirms acceptance.
- Do not download geographic datasets for menu checks. Report checks actually run.
