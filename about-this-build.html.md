# About this build

This documentation was built on **2026-12-24 15:00 UTC** from commit 61ab1e2 on branch main, for **culpa 0.0.18** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 61ab1e2bf5d911225c3e52c377ca3ba5c1315f9e |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/culpa          |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/culpa                                                                  |
| Run          | 51609788879                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 61ab1e2bf5d911225c3e52c377ca3ba5c1315f9e (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme sphinxawesome_theme) |
| accent        | #00658b                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.0.18, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/i2mint/culpa && cd culpa
git checkout 61ab1e2bf5d911225c3e52c377ca3ba5c1315f9e
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
