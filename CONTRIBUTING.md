# Contributing

Start with an isolated reproducer and a measurable invariant. Please discuss
new fault models, dependencies or changes to schema and replay semantics in
an issue first. Focused fixes with tests can come directly as pull requests.
Never attach private traces. Contributors are responsible for understanding
and verifying their patches, including tool-assisted changes.

Use Linux with Python 3.12 for the pinned development environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
ruff check .
ruff format --check .
mypy crashmatrix tests examples recovery.py refunds.py demo.py benchmark.py test_crashmatrix.py
coverage run -m pytest -q --junitxml=results.xml
coverage combine
coverage report -m
python -m build
```

The legacy launcher shares the package name and is exercised through the
CLI. Pass the paths above to mypy to avoid a duplicate module. Run tests from
the checkout root. Avoid concurrent coverage runs in one checkout. SIGKILL
prevents workers from flushing coverage, so verify termination via observed
exit codes, independent state and tests. If editing recovery.py, regenerate
the versioned fixtures in a fresh folder and review the changed traces and
hashes. Explain why the old regression still applies. Code is Apache-2.0.
