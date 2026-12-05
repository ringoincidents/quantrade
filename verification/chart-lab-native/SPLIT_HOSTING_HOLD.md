# QT-CL-26-06: split hosting candidate / HOLD
- Reconciles PR #183 with latest #173 7ecf8a7c879c8b0490ba9bc664edd15a86a22dfa; original feature paths did not overlap.
- Railway: existing single-owner authenticated Office, new Chart Lab frontend client, no canonical research DB, no new service or spending.
- Vultr: existing encrypted-mount gate, dedicated pre-provisioned 0600 chart-lab-v03.sqlite, existing native synthetic research engine, separate bounded mTLS + directional HMAC endpoint. No Stage A route or keys reused. Backend startup explicitly opt-in; no provisioning.
- Nonce claimed durably before execution; reject replay, do not automatically retry ambiguous mutations. Read existing session to reconcile; creation outcome may be uncertain if response lost. No claim of exactly-once completion.
- Frontend remote mode requires explicit approved HTTPS URL, CA, client cert and private key files, independent request/response key files. Backend needs corresponding server cert, client CA, keys, approved encrypted mount and explicit bind/port.
- Both sides require verification on the actual hosts (clock, CA/peer identities, firewall, resources, approved storage, rollback). No actual credentials or host values included. No production deployment authorized by this candidate alone.
- Existing stage-a-office has no persistent volume, public domain or remote Chart Lab authority. Do not change it. Existing private-office-auth is on a separate design branch; its functionality must be reconciled before replacement.
- Real market data, real AI, external orders, provider access remain disabled. Research session text is private; do not send externally.
