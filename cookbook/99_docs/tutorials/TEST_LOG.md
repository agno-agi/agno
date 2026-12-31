# Tutorial checks

## 25 December 2026

Both environments passed 26 offline scenarios across seven scripts. See [document processing](document_processing/TEST_LOG.md) for the four extraction scripts and [product agents](product_agents/TEST_LOG.md) for two scripts and the existing FAQ example. No live requests or server listeners were used.

Both environments passed another 27 offline scenarios across [deep research](deep_research/TEST_LOG.md) and [operations](operations/TEST_LOG.md). The tests used local model and MCP substitutes without external requests.

The [knowledge](knowledge/TEST_LOG.md), [data](data_agents/TEST_LOG.md) and [coding](coding/TEST_LOG.md) tutorials passed focused offline checks in both environments. AgentOS ran in process. The checks used temporary state, local model and network fixtures and no live PostgreSQL service.
