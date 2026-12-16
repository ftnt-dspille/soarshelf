#### 1.0.3

##### What's Changed

- **Output schema for Run Python**, taken from real responses captured on a live FortiSOAR 8.0.1 box (the operation was executed there through the integration service): the step result is `{"code_output": <what the snippet returned>}`, so a playbook author can map a step's result into the next step without guessing the shape.
- **Three new use-case playbooks** (the sample collection grows from two to five, "Sample - Code Runner (Unrestricted) - 1.0.3"):
  - Parse: Extract Indicators from Raw Text — pull URLs, e-mails, SHA256/SHA1/MD5 hashes, IPv4 addresses (public vs internal RFC1918; Python's `is_private` alone misfiles the documentation ranges) and domains out of raw text, then build one row per indicator ready for the Indicators module.
  - Evidence: Package Findings as a Hashed CSV — write findings to a CSV on the FortiSOAR node, read it back, compare the write-time SHA256, and remove the file so nothing is left behind.
  - Queue: Rank Alert Backlog by SLA Breach — age each open alert against a severity SLA (critical 4 h, high 8 h, medium 24 h, low 72 h, overridable) and rank breached, at-risk and healthy work; unparsable rows are reported, not dropped.
- **Fix: Enrich: Classify and Prioritise Indicators** filed the documentation ranges (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24) as private and sent them to "review by hand". It now treats only RFC1918, loopback and link-local addresses as internal, like the Parse playbook.
- All five sample playbooks imported and ran to completion on the live box; the result is recorded in the item's `tested` entry.

#### 1.0.2

##### What's Changed

- **Sample use-case playbooks** ("Sample - Code Runner (Unrestricted) - 1.0.2"), each chaining several Run Python steps with decisions between them:
  - Triage: validate an event posted as JSON text (required fields, types, score range), score it, and open an alert only when the top score reaches the threshold.
  - Enrich: drop duplicates from a batch of indicators, classify them (public IPv4, private IPv4, SHA256, MD5, domain, URL, unknown) and split them into block candidates and review items.
- Live end-to-end harness for the collection (tests/live/use_cases_e2e.py), run against a FortiSOAR 8.0.1 box.
