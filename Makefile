PY ?= python3
export PYTHONDONTWRITEBYTECODE = 1

.PHONY: check test validate budget prove facts

## check: unit tests (every must-block and must-allow row, rename round trip), validate, budget, prove, README facts
check: test validate budget prove facts

test:
	$(PY) -B -m unittest discover -s scripts/tests -p 'test_*.py'
	$(PY) -B -m unittest discover -s examples/prove -p 'test_*.py'
	cd examples/demo-app && $(PY) -B -m unittest discover -s tests -p 'test_*.py'

validate:
	$(PY) -B scripts/validate.py kit

budget:
	$(PY) -B scripts/budget-check.py

## prove: the seven scripted scenarios (skipped with a note while examples/prove/run.py is absent)
prove:
	@if [ -f examples/prove/run.py ]; then $(PY) -B examples/prove/run.py; \
	else echo "prove: SKIPPED (examples/prove/run.py absent)"; fi

## facts: the README's generated numbers equal the tree
facts:
	$(PY) -B scripts/validate.py facts
