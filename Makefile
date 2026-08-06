PYTHON ?= python3

.PHONY: data-build data-validate test verify

data-build:
	$(PYTHON) scripts/dataset/build_reconstructed_dataset.py

data-validate:
	$(PYTHON) scripts/dataset/validate_reconstructed_dataset.py --write-report

test:
	$(PYTHON) -m unittest discover -s tests -v

verify: data-build data-validate test

