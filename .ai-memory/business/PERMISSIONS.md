# Permissions

- Anonymous: health and access-key login. No workflow, run, event, approval or credential access.
- Local operator: owned graph editing, publication, execution, cancellation, review, replay, eligible run deletion and destination-bound credentials.
- Administrator: configures trusted HTTPS aliases through the process environment. This release provisions one local operator.
- API tests verify foreign-ID access, cross-origin mutations, mismatched hashes and duplicate decisions.
