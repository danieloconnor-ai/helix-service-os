# helix-service-os
A commercial contractor’s operating system. Follow a three-site contract from supervisor sign-off to the client’s invoice and weekly handover review. Fictional portfolio project.

## [Try the live HELIX Service OS demo](https://helix-service-os-demo.pages.dev/)

Sign off the last of three sites, then open the client’s invoice draft to see the completed areas behind each charge. In the weekly review, approve a change to the handover workflow and compare the results in a simulated following week. Each visit starts with fresh fictional records in a browser-based PostgreSQL database. No login required.

### Try one job from sign-off to invoice

1. As the supervisor, open Riverside Works. Read the completed areas and sign off the last site.
2. Open the client’s invoice draft. Choose a charge and check which completed areas justify it.
3. In Weekly review, approve the readiness-note change. Run the simulated following week and compare the handovers.

You’ve finished when you can trace a charge to its site and explain what the new readiness note tells the client.

The [public interface source](interface/) contains the three hand-authored files for this release. The [immutable deployed bundle](https://599279da.helix-service-os-demo.pages.dev/) also includes the PostgreSQL browser engine, fictional SQL fixture and artwork.

The [invoice replay check](tests/invoice_replay.sql) runs after the published `contract.sql` fixture in a fresh PostgreSQL-compatible database. It checks an unsigned contract, reconciles all three charges and repeats invoice creation. The check rolls back its changes.
