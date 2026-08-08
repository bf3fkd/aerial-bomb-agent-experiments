PYTHON ?= python3

.PHONY: data-build data-validate test verify

data-build:
	PYTHONPATH=src $(PYTHON) scripts/dataset/build_reconstructed_dataset.py

data-validate:
	PYTHONPATH=src $(PYTHON) scripts/dataset/validate_reconstructed_dataset.py --write-report

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

verify: data-build data-validate test
