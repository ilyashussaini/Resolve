# Publication audit

Reviewed the proposed public-demo working tree and history reachable from all refs in the full local clone at the PR #3 baseline (`09e30b8`, 12 commits and 102 distinct file blobs).

| Scope | Result |
| --- | --- |
| Git content and metadata | Inspected historical filenames, commit messages and author/committer email domains. Reviewed signature matches for Stripe keys and client secrets, common access tokens, private keys, credential-bearing URLs, literal passwords, card numbers, email addresses and home-directory paths. The database URL in Compose contains the checked-in local development database password. The database port is internal to Compose. Author metadata uses GitHub addresses. |
| Source and fixtures | The reviewed case records use synthetic identities and transactions. The compressed benchmark CSV contains order counts, implementation, repetition, case index and latency measurements. No environment file, database export or browser trace appeared in the historical file inventory. |
| Screenshots | Visually inspected all five tracked PNGs, including the two previous-design captures. They show synthetic cases. PNG chunk inspection found only image header, pixel data and end chunks. |
| Sandbox acceptance documentation | The acceptance notes identify the genuine Stripe **test-mode** operation by provider object and event IDs, amount, time and generic reviewer identity. These IDs are historical evidence and would be visible in a public repository. They do not authenticate requests. |
| Public build | Built with `npm run build:demo`. Inspected the output inventory and scanned the compiled text assets. The output contained HTML, CSS, JavaScript, bundled fonts and the Pages headers file. Found no credential signatures, reviewer configuration names, Stripe API endpoint, documented acceptance IDs or source maps. |

**Publication boundary.** Deploy only `frontend/dist-demo`. Keep local environment files, database volumes, browser traces and tunnel or CLI output private. Repository publication would also disclose its commit authorship and the documented sandbox IDs. This review covers reachable local Git content and the inspected build. Signature scans cannot establish the absence of every possible secret. Remote PR discussions, CI logs and uploaded artifacts require their own review before changing repository visibility.
