# Engineering references

References were shallow-cloned and reviewed on 13 December 2026. No external repository was copied into the application.

| Source | Reviewed revision | License or terms | Decisions |
| --- | --- | --- | --- |
| [free-for-dev](https://github.com/ripienaar/free-for-dev) | `c2c5233545599ffdfd98840bc1c126c76a4804b3` | Repository license and per-service terms both apply. The catalog does not guarantee that a tier remains free or fits industrial data. | Keep local Compose for development. Avoid moving industrial data to a listed SaaS service without a security, retention and cost review. Use GitHub Actions already configured. |
| [Andrej Karpathy skills](https://github.com/multica-ai/andrej-karpathy-skills) | `2c606141936f1eeef17fa3043a72095b4765b9c2` | MIT | Apply Think Before Coding, Simplicity First, Surgical Changes and Goal-Driven Execution through `AGENTS.md`. |
| [Paperclip](https://github.com/paperclipai/paperclip) | `53f8bc13a5edc587f26faf97df1e607cc76b8a30` | MIT | Optional engineering coordination control plane. It does not replace Drishya's API, database or controls boundaries. |

## Paperclip evaluation

The current machine has Node `v24.22.1`, npm `11.19.1` and Docker `29.10.1`. The reviewed install guide requires Node 24.11 or newer and lists WSL2 for supported Windows development. The current npm registry reported `paperclipai@2026.1207.0`. Its package integrity is available from npm metadata. The documented browser approval model lets a person authorize CLI access; a company name alone does not restrict a key. The agent permission guide describes default agent access as a deny boundary with explicit grants.

Paperclip was not installed or started. Its test drive can launch agent execution and its official docs require reviewed access, workspace permissions and budgets before unattended work. No separate Paperclip runtime, identity, cost limit or human-approved workspace is configured here. This integration remains an evaluation item, not an operational dependency. Use the task contract and independent review rules in `AGENTS.md` meanwhile.

The free-for-dev catalog is informational, changes over time and is not a provider endorsement. Candidate monitoring, hosting or LLM services require current pricing, retention, regional processing and security review before adoption. No service from the catalog was added.
