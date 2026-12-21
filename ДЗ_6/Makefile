PYTHON ?= python

.PHONY: setup test mcp_stdio mcp agent experiments

setup:
	$(PYTHON) -m pip install -r requirements_dz6.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

mcp_stdio:
	MCP_TRANSPORT=stdio $(PYTHON) mcp-server.py

mcp:
	MCP_TRANSPORT=http MCP_PORT=8765 $(PYTHON) mcp-server.py

agent:
	$(PYTHON) main.py

experiments:
	$(PYTHON) run_experiments.py --live
