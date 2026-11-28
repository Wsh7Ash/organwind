# Contributing

## Before you start

Open an issue describing the change. Wind-system modelling changes need a
physical or engineering justification, not only a code preference.

## Development

```bash
python -m unittest discover -s tests -v
python -m compileall -q organwind
bash scripts/demo.sh
```

Python 3.11+ and the standard library only. Keep the package importable with
`python -m organwind`.

## Style

- Match the existing module layout and naming.
- Add a test for every behaviour change.
- Keep reports deterministic: no clocks, randomness or environment-dependent
  output.
- Update `docs/USAGE.md` when the schema changes and `RESULTS.md` when observed
  numbers change.

## Pull requests

- One concern per pull request.
- State which commands you ran and their results.
- Do not commit `__pycache__`, local reports or generated results.
- Do not weaken validation or verifier checks to make a test pass.

## Reporting modelling errors

If you believe an equation, coefficient or limit is wrong, include the source
and a worked example. Conventional values differ between workshops; the tool
aims to be explicit about its assumptions rather than to hide them.
