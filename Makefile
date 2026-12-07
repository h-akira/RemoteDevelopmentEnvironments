.PHONY: stateful-plan stateful-apply plan apply destroy outputs

PYTHON ?= python3

stateful-plan:
	$(PYTHON) scripts/resource_manager.py stateful-plan

stateful-apply:
	$(PYTHON) scripts/resource_manager.py stateful-apply

plan:
	$(PYTHON) scripts/resource_manager.py plan

apply:
	$(PYTHON) scripts/resource_manager.py apply

destroy:
	$(PYTHON) scripts/resource_manager.py destroy

outputs:
	$(PYTHON) scripts/resource_manager.py outputs
