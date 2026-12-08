# ReviewGate

A browser workbench for one help-desk decision: **when should a classifier route a ticket automatically, and when should a person decide?** The queue and reference labels are synthetic. The project is a local demo, not a production support integration.

## What the demo shows

| View | Interview talking point |
| --- | --- |
| **Policy dashboard** | Move a confidence cutoff and see coverage, automated accuracy, queue size and missed urgent cases change together. |
| **Review budget sandbox** | Change the cost of a missed urgent ticket, the cost of review, and the team's maximum manual share. The policy is selected on validation aggregates and applied separately to the held-out dashboard. |
| **Human review workbench** | Inspect evidence and the model's leading factors. Accept its suggestion or override it with a reason. The simulated reference label is not shown in the review UI until you choose. |
| **Audit trail** | Each write preserves the model prediction, confidence, cutoff, reviewer choice, reason and timestamp. SQLite persists decisions after refresh or restart and rejects a duplicate decision for the same ticket. |

On the held-out mock queue, **auto-route all** makes 17 urgent misses with 100% coverage and 87.3% automated accuracy. The validation-selected **78% cutoff** makes four urgent misses among its automatic decisions, reaches 96.6% automated accuracy, and sends 73 of 220 tickets to review. Deferred cases are not assumed to be resolved.

A concise walkthrough is to compare those two presets, set the manual budget to zero, then return to the validation policy and override one uncertain ticket. The reduced budget exposes operational constraints; the audit demonstrates exactly where human ownership begins.

## Model and engineering choices

- Logistic regression uses ticket metadata such as number of reports, age, and whether a workaround exists. Subject text provides context for the operator but is not a model feature.
- Frozen deterministic splits have 800 training, 280 validation and 220 test tickets. Validation chooses temperature by log loss and a default operating point by coverage subject to accuracy and minimum sample size constraints. The budget sandbox also uses validation aggregates only.
- The loss sandbox adds points for manual review, missed urgent tickets, and false urgent auto-routes. It does not model reviewer mistakes or queue latency. Policy comparisons on the test dashboard are exploratory, not a new validation round.
- Benchmark metrics never change after a human action, so reviewer corrections cannot retroactively improve the model score. The reference is hidden only in the UI; synthetic labels are available in the local benchmark API.
- The audit is a single-operator local SQLite log. A real rollout would need auth, versioned policies, assignment and escalation behavior, actual reviewer metrics, and performance monitoring on real data.

## Dashboard

![ReviewGate policy dashboard and support queue](docs/reviewgate-demo.png)

See [local setup and verification](docs/RUN.md) for operational instructions.

The same workbench can be hosted on Vercel. Without a database it keeps reviews only in the active browser tab; a configured Postgres deployment persists simulated decisions in a separate anonymous browser session. See [deployment details](docs/VERCEL.md).
