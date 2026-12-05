# QT-CL-26-05 — private Office deployment candidate (HOLD)

Existing Office Auth protects the new /chart-lab path; existing deployment configuration is unchanged. Default disabled. No new service, public data rights, paid inference, accounts, orders or provider calls. Only synthetic fixture data. The legacy standalone loopback server is not exposed.

Storage: explicit pre-provisioned 0600 chart-lab-v03.sqlite in the existing approved encrypted owner directory, existing runtime mount gate, no fallback. QT_CHART_LAB_ENABLED=1 and QT_CHART_LAB_DB require actual verified private storage acceptance. Stage A source/receiver mode disables these routes. No automatic activation.

This is a source candidate, not a Railway or Vultr deployment. Build KLineChart bundle before enabling; packaging, full regression, real browser authenticated flow, encrypted mount verification, rollback and independent acceptance remain gates. Existing service/account connection must be restored before deployment. No secrets in repo or chat.
