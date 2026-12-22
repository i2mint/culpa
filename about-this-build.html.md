# About this build

This documentation was built on **2026-12-22 07:17 UTC** from commit e2a799d on branch main, for **culpa 0.0.9** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.0.9) is behind the latest release on PyPI (0.0.10): `pip install culpa` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | e2a799da9b1de617239de884146fe605c630acb6 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/culpa          |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/culpa                                                                  |
| Run          | 50998140127                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | e2a799da9b1de617239de884146fe605c630acb6 (in the history of the built commit) |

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

Latest release: 0.0.10, newer than the documented version (0.0.9).

## Reproduce

```bash
git clone https://github.com/i2mint/culpa && cd culpa
git checkout e2a799da9b1de617239de884146fe605c630acb6
pip install "epythet==0.2.26"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
