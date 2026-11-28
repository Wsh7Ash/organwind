# Security policy

## Supported versions

The latest release on `main` is supported.

## Reporting a vulnerability

Report suspected security issues through GitHub's private vulnerability
reporting on this repository. Do not open a public issue containing a working
exploit. Please include the input file, command and observed behaviour.

## Threat model

`organwind` reads one local JSON file and optionally writes one local JSON
report. It has no network access, no subprocess calls, no credentials, no
environment secrets and no authentication.

Relevant risks and mitigations:

- **Malformed or hostile input.** Every field is type-checked and bounded; the
  network must be a tree; catalogue and step counts are limited in the parser;
  the search frontier is capped. Invalid input exits with code 2 and a message.
- **Very large inputs.** Node, edge and catalogue counts are not unlimited in
  principle; a huge tree can still cost time in the dynamic program. The
  frontier cap bounds memory, and the tool is intended for one organ at a time.
- **Report tampering.** `verify` re-derives the design from the embedded input
  and rejects edited diameters, losses, costs and status.
- **Secrets in reports.** The report embeds the input the user supplied. Do not
  put credentials or personal data in a design file; nothing else is collected.

## Engineering limits

This is a design aid, not a certified engineering or safety product. A design
that passes the checks is not proof that a real instrument will hold pressure
under every playing condition. Have the wind system reviewed and measured by a
qualified organ builder before construction.
