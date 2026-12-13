#### 1.0.2

##### What's Changed

- **Sample use-case playbooks** ("Sample - Code Runner (Unrestricted) - 1.0.2"), each chaining several Run Python steps with decisions between them:
  - Triage: validate an event posted as JSON text (required fields, types, score range), score it, and open an alert only when the top score reaches the threshold.
  - Enrich: drop duplicates from a batch of indicators, classify them (public IPv4, private IPv4, SHA256, MD5, domain, URL, unknown) and split them into block candidates and review items.
- Live end-to-end harness for the collection (tests/live/use_cases_e2e.py), run against a FortiSOAR 8.0.1 box.
