---
name: graph-engineering
description: Teaches an agent graph engineering — both halves. Knowledge graphs (ontology design, entity/relation/event extraction, fusion, GraphRAG/memory serving; distilled from Southeast University's graduate Knowledge Graph course) and task graphs (agent orchestration — parallel fan-out, verifier separation, the stop rule, human gates). Use when building knowledge graphs, extracting entities/relations, designing ontologies, graph memory, or orchestrating multi-agent workflows as a task graph.
---

# Graph Engineering

Graph engineering is the discipline of designing the structures agents work through — not the prompts. It has two halves:

1. **Knowledge graphs** — what agents remember. Nodes are entities and facts, edges are relationships with time and provenance. The 9-stage pipeline covers it:
   - Stage 1: Scope & value test (confirm multi-hop value)
   - Stage 2: Knowledge representation choice (property graph in SQLite with typed edges, timestamps, provenance)
   - Stage 3: Ontology modeling (entity types, relation types with domain/range, attributes)
   - Stage 4: Entity extraction (NER with span & source pointer)
   - Stage 5: Relation extraction (typed edges with domain/range checks)
   - Stage 6: Event extraction (events as first-class nodes with trigger, arguments, time)
   - Stage 7: Quality gate (precision target >= 90% before fusion)
   - Stage 8: Knowledge fusion (blocking + matching + merge policy to dedupe entities)
   - Stage 9: Serve to LLMs (GraphRAG subgraph retrieval, graph-as-memory, path reasoning)

2. **Task graphs** — how agents work. Nodes are jobs, edges are execution dependencies:
   - Parallel fan-out
   - Separate verifier contexts (reviewer, auditor)
   - The stop rule (bounded loops, max 3 cycles)
   - Human gates for irreversible/high-risk actions

## Core Invariants for Prism
- **Schema First**: An ontology must define allowed entity types (`error`, `solution`, `file`, `module`, `decision`, `task`) and precise relation verbs (`CAUSED_BY`, `RESOLVED_IN`, `DEFINED_IN`, `DEPENDS_ON`, `VERIFIED_BY`).
- **Provenance on Every Fact**: Every memory node and edge stores `source_session`, `created_at`, and confidence weight.
- **Task Graph Orchestration**: Swarm coordination maps directly to a DAG with distinct phases: Specification -> Task Breakdown -> Parallel/Sequential Execution -> Verification -> Review Gate.
