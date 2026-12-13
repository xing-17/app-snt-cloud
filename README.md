# app-snt-cloud

snt cloud platform on AWS: infrastructure as code with Pulumi (Python), driven by YAML configuration.

## Concepts

| Concept  | Meaning                                                       | Example                        |
|----------|---------------------------------------------------------------|--------------------------------|
| Platform | A cloud platform; owns accounts and modules                   | `snt-cloud` (code `snt`)       |
| Account  | An AWS account of the platform, with its region and resources | `snt-cloud-prod` (code `prod`) |
| Module   | A deployable unit of infrastructure, one Pulumi project       | `storage`                      |
| Stack    | A module deployed to an account (a Pulumi stack)              | `snt-prod-storage-stack`       |

A stack is identified by its coordinate (`StackCoord`): `<platform>-<account>-<module>-stack`.
The Pulumi project is the module code.

## Layout

```
engine/                      reusable framework (no platform-specific code)
  bootstrap/                 per-account bootstrap: Pulumi state bucket and parent role
  package/                   package items (PyPI, GitHub) and the store they are fetched into
  profile/                   validated settings read from platform.yml / account.yml / module.yml
  stack/                     Pulumi stack framework (context, component, outputs, program, upstream)
  util/                      helpers for env files, environment variables, paths, pip and time
  workspace/                 the app root and its platforms, accounts, modules and module graph
platforms/
  <platform>/
    platform.yml             platform settings
    platform.env             optional env shared by the platform
    accounts/<account>/
      account.yml            account id, region, bootstrap, resources, tags
    modules/<module>/
      module.yml             module code, description, upstream_modules
      module.env             optional env of the module
      Pulumi.yaml            Pulumi project file
      __main__.py            Pulumi entry: StackProgram.from_module(...).run()
      module.py              the module's Stack (subclass of StackFramework)
      components/<name>/     StackComponent classes holding the actual resources
```

A module is a package named after its directory (`vpn.module`, `vpn.components...`) and its code
uses relative imports. `StackProgram.from_module` and pytest (`pythonpath` in `pyproject.toml`)
put the `modules` directory on `sys.path`.

## How it fits together

```mermaid
flowchart LR
    YAML[platform / account / module .yml] --> Profile
    Profile --> Workspace
    Workspace --> StackContext
    StackContext --> StackProgram
    StackProgram --> Stack[Stack: StackFramework]
    Stack --> Component[StackComponent: resources]
    Stack -->|outputs| Upstream[StackUpstream of downstream modules]
```

1. `profile` parses and validates the YAML files (Jinja templates such as `{{ account.name }}` are rendered).
2. `workspace` loads every platform, its accounts and modules, and validates the module dependency graph
   (`upstream_modules`) up front, so duplicates and cycles fail early.
3. `StackContext` is the read-only view of one stack. `resources`, `tags` and env are layered
   platform -> account -> module, later layers win.
4. `StackProgram.from_module(...).run()` in a module's `__main__.py` imports the module's `Stack`, builds it, injects the dotenv and exports outputs.
5. A `Stack` composes `StackComponent`s; each component creates its resources under itself
   and publishes outputs. Output keys are `<resource name>/<attribute>`, e.g. `vpc/main/id`, with the
   same string as the Pulumi resource name. Other stacks read them with `StackUpstream`.

## Adding a module

1. Create `platforms/<platform>/modules/<module>/` with `module.yml`, `Pulumi.yaml`, `__main__.py` and `module.py`.
2. Put resources in `components/<name>/` as `StackComponent` subclasses; read their settings with
   `self.context.get_resources([...])`. Stack-level tags (`context.tags`) are applied by the
   provider as `default_tags`; a resource only sets tags about itself: `resource_name` and `resource_key` (its key in
   the settings); `Name` (console) only where a module needs it, e.g. vpc.
3. Add the resource settings to the `resources` section of each `account.yml` that deploys the module.
4. If it depends on other modules, list them in `upstream_modules` of `module.yml`.

## Development

```sh
make env      # uv sync
make test     # uv run pytest
make lint     # ruff format + check
```

Unit tests live next to the code in `tests/` (`*_unit.py`); end-to-end tests are in `engine/_test/`.