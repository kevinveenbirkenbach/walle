# Inventory templates

The general part of both inventories. No value of one home stands here.

- `config.env.example`: copy it to `config.env` for the scripts of the control host.
- `vars.example.yml`: copy it to `vars.yml` and fill in the values the templates ask for.
- `host_vars/` and `group_vars/`: the templates that `make render` fills from `vars.yml` and [access.yml](../access.yml).
