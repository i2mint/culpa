# About this build

This documentation was built on **2026-12-22 16:38 UTC** from commit 828eddc on branch main, for **culpa 0.0.13** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.13) is behind the latest release on PyPI (0.0.14): `pip install culpa` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 828eddc8985599ef7f719c1f2340fdfefbe307e5 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/culpa          |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/culpa                                                                  |
| Run          | 51111520917                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 828eddc8985599ef7f719c1f2340fdfefbe307e5 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.26  |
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

Latest release: 0.0.14, newer than the documented version (0.0.13).

## Reproduce

```bash
git clone https://github.com/i2mint/culpa && cd culpa
git checkout 828eddc8985599ef7f719c1f2340fdfefbe307e5
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
